"""Order creation, totals, idempotency, transitions and pagination."""

from __future__ import annotations

import pytest

from tests.conftest import create_order, make_payload


def test_create_order_computes_total_server_side(client, payload):
    order = create_order(client, payload)
    assert order["status"] == "PENDING"
    assert order["currency"] == "EUR"
    # 2 * 4999 + 1 * 2599, computed by the server in integer cents.
    assert order["total_cents"] == 12597
    assert [item["line_total_cents"] for item in order["items"]] == [9998, 2599]


def test_client_cannot_inject_total(client):
    payload = make_payload(total_cents=1)
    assert client.post("/orders", json=payload).status_code == 422


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.update(items=[]),
        lambda p: p.update(customer_email="not-an-email"),
        lambda p: p.update(currency="eur"),
        lambda p: p["items"][0].update(quantity=0),
        lambda p: p["items"][0].update(unit_price_cents=-1),
        lambda p: p["items"][0].update(sku="bad sku!"),
        lambda p: p["items"].append(dict(p["items"][0])),  # duplicate sku
    ],
)
def test_validation_rejects_bad_payloads(client, mutate):
    payload = make_payload()
    mutate(payload)
    assert client.post("/orders", json=payload).status_code == 422


def test_get_order_and_404(client):
    order = create_order(client)
    response = client.get(f"/orders/{order['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == order["id"]
    assert response.headers["X-Cache"] == "MISS"  # Redis disabled in tests
    assert client.get("/orders/does-not-exist").status_code == 404


def test_idempotent_replay_returns_original(client, payload):
    headers = {"Idempotency-Key": "checkout-123"}
    first = client.post("/orders", json=payload, headers=headers)
    second = client.post("/orders", json=payload, headers=headers)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.headers["Idempotent-Replay"] == "true"
    assert second.json()["id"] == first.json()["id"]
    assert client.get("/orders").json()["total"] == 1


def test_idempotency_key_reuse_with_different_payload_conflicts(client, payload):
    headers = {"Idempotency-Key": "checkout-456"}
    assert client.post("/orders", json=payload, headers=headers).status_code == 201
    changed = make_payload(customer_email="outro@example.com")
    assert client.post("/orders", json=changed, headers=headers).status_code == 409


def test_without_key_each_post_creates_a_new_order(client, payload):
    first = create_order(client, payload)
    second = create_order(client, payload)
    assert first["id"] != second["id"]


def _transition(client, order_id, status):
    return client.patch(f"/orders/{order_id}/status", json={"status": status})


def test_full_happy_path_lifecycle(client):
    order = create_order(client)
    for target in ("PAID", "SHIPPED", "DELIVERED"):
        response = _transition(client, order["id"], target)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == target


@pytest.mark.parametrize(
    ("path", "invalid"),
    [
        ([], "SHIPPED"),  # cannot skip PAID
        ([], "DELIVERED"),
        ([], "PENDING"),  # same status is not a transition
        (["PAID"], "DELIVERED"),
        (["PAID"], "PENDING"),
        (["PAID", "SHIPPED"], "CANCELLED"),
        (["PAID", "SHIPPED", "DELIVERED"], "CANCELLED"),  # terminal
        (["CANCELLED"], "PAID"),  # terminal
    ],
)
def test_invalid_transitions_are_rejected(client, path, invalid):
    order = create_order(client)
    for step in path:
        assert _transition(client, order["id"], step).status_code == 200
    response = _transition(client, order["id"], invalid)
    assert response.status_code == 409
    assert "cannot transition" in response.json()["detail"]


def test_cancel_from_pending_and_paid(client):
    pending = create_order(client)
    assert _transition(client, pending["id"], "CANCELLED").status_code == 200
    paid = create_order(client)
    _transition(client, paid["id"], "PAID")
    assert _transition(client, paid["id"], "CANCELLED").status_code == 200


def test_transition_unknown_order_and_bad_status(client):
    assert _transition(client, "nope", "PAID").status_code == 404
    order = create_order(client)
    assert _transition(client, order["id"], "REFUNDED").status_code == 422


def test_pagination_and_status_filter(client):
    ids = [create_order(client)["id"] for _ in range(5)]
    _transition(client, ids[0], "PAID")
    _transition(client, ids[1], "PAID")

    page1 = client.get("/orders", params={"limit": 2, "offset": 0}).json()
    page2 = client.get("/orders", params={"limit": 2, "offset": 2}).json()
    page3 = client.get("/orders", params={"limit": 2, "offset": 4}).json()
    assert page1["total"] == 5
    assert [len(p["items"]) for p in (page1, page2, page3)] == [2, 2, 1]
    seen = [o["id"] for p in (page1, page2, page3) for o in p["items"]]
    assert sorted(seen) == sorted(ids)  # no duplicates, none missing

    paid = client.get("/orders", params={"status": "PAID"}).json()
    assert paid["total"] == 2
    assert all(o["status"] == "PAID" for o in paid["items"])


def test_pagination_bounds_are_validated(client):
    assert client.get("/orders", params={"limit": 0}).status_code == 422
    assert client.get("/orders", params={"limit": 101}).status_code == 422
    assert client.get("/orders", params={"offset": -1}).status_code == 422


def test_delete_only_cancelled_orders(client):
    order = create_order(client)
    assert client.delete(f"/orders/{order['id']}").status_code == 409
    _transition(client, order["id"], "CANCELLED")
    assert client.delete(f"/orders/{order['id']}").status_code == 204
    assert client.get(f"/orders/{order['id']}").status_code == 404
