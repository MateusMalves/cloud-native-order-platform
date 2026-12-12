"""Promotion injection: Terraform outputs -> prod overlays, with gate."""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "inject_terraform_outputs", ROOT / "scripts" / "inject_terraform_outputs.py"
)
assert _spec and _spec.loader
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

FAKE_OUTPUTS = {
    "rds_master_secret_arn": {
        "value": "arn:aws:secretsmanager:eu-west-1:123456789012:secret:rds!db-abc"
    },
    "app_config_secret_name": {"value": "order-platform-prod/app-config"},
    "app_iam_role_arn": {"value": "arn:aws:iam::123456789012:role/order-platform-prod-app"},
    "artifacts_bucket": {"value": "order-platform-prod-artifacts-xyz"},
    "aws_region": {"value": "eu-west-1"},
}


@pytest.fixture()
def overlay_root(tmp_path: Path) -> Path:
    for rel in ("k8s/overlays/prod", "k8s/overlays/prod-secrets"):
        shutil.copytree(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_gate_fails_on_placeholders(overlay_root: Path) -> None:
    hits = mod.find_placeholders(overlay_root)
    assert any("REPLACE-ME-rds-master-secret-arn" in h for h in hits)
    assert any("111122223333" in h for h in hits)
    assert mod.main(["--root", str(overlay_root), "--check"]) == 1


def test_inject_fixture_outputs_then_gate_passes(overlay_root: Path, tmp_path: Path) -> None:
    outputs = tmp_path / "tf.json"
    outputs.write_text(json.dumps(FAKE_OUTPUTS))
    assert mod.main(["--root", str(overlay_root), "--outputs", str(outputs)]) == 0
    assert mod.main(["--root", str(overlay_root), "--check"]) == 0
    external = (overlay_root / "k8s/overlays/prod-secrets/externalsecret.yaml").read_text()
    assert external.count(FAKE_OUTPUTS["rds_master_secret_arn"]["value"]) == 5
    sa = (overlay_root / "k8s/overlays/prod-secrets/serviceaccount.yaml").read_text()
    assert FAKE_OUTPUTS["app_iam_role_arn"]["value"] in sa
    cm = (overlay_root / "k8s/overlays/prod/patches/configmap.yaml").read_text()
    assert "order-platform-prod-artifacts-xyz" in cm and "eu-west-1" in cm


def test_inject_is_idempotent_and_updates(overlay_root: Path, tmp_path: Path) -> None:
    outputs = tmp_path / "tf.json"
    outputs.write_text(json.dumps(FAKE_OUTPUTS))
    assert mod.main(["--root", str(overlay_root), "--outputs", str(outputs)]) == 0
    changed = json.loads(json.dumps(FAKE_OUTPUTS))
    changed["app_iam_role_arn"]["value"] = "arn:aws:iam::123456789012:role/other"
    outputs.write_text(json.dumps(changed))
    assert mod.main(["--root", str(overlay_root), "--outputs", str(outputs)]) == 0
    sa = (overlay_root / "k8s/overlays/prod-secrets/serviceaccount.yaml").read_text()
    assert "role/other" in sa and "order-platform-prod-app" not in sa


def test_missing_output_fails_loudly(overlay_root: Path, tmp_path: Path) -> None:
    outputs = tmp_path / "tf.json"
    outputs.write_text(json.dumps({"aws_region": {"value": "eu-west-1"}}))
    assert mod.main(["--root", str(overlay_root), "--outputs", str(outputs)]) == 1
    # Nothing was half-injected.
    assert mod.find_placeholders(overlay_root)
