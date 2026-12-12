# Cloud-Native Order Platform

A production-shaped order service and the complete platform around it: AWS
infrastructure with Terraform, Kubernetes delivery with Kustomize and
Argo CD GitOps, host configuration with Ansible, full observability with
Prometheus, Grafana and Loki, and CI/CD with GitHub Actions. One
repository, every layer versioned, every layer validated in CI.

**Stack:** Python · FastAPI · PostgreSQL · Redis · Docker · Kubernetes ·
Terraform · Ansible · AWS (EKS, RDS, ElastiCache, S3, ECR, IAM/IRSA, KMS) ·
GitHub Actions · Argo CD · Prometheus · Grafana · Loki · OpenTelemetry ·
Bash

## Architecture

```mermaid
flowchart LR
    Client --> Ingress[Ingress + TLS]
    Ingress --> API[Order API<br/>FastAPI]
    API --> PG[(PostgreSQL<br/>RDS)]
    API --> Redis[(Redis<br/>ElastiCache)]
    API --> S3[(S3 artifacts<br/>IRSA)]
    API -- /metrics --> Prom[Prometheus]
    API -- JSON logs --> Loki[Loki]
    API -- traces --> OTEL[OpenTelemetry]
    Prom --> Grafana[Grafana dashboards]
    Loki --> Grafana
    GH[GitHub Actions] -- build, scan, push GHCR --> Argo[Argo CD]
    Argo -- sync waves --> API
    TF[Terraform] --> EKS[EKS cluster]
    EKS --> API
```

## The service

An orders API built like a product, not a demo:

- `POST /orders` with idempotency keys — safe retries, replay detection,
  payload-hash conflict returns `409`
- Order state machine `PENDING → PAID → SHIPPED → DELIVERED`, with
  `CANCELLED` from `PENDING`/`PAID`; invalid transitions return `409`
- Totals always calculated server-side in integer cents; clients cannot
  inject prices or totals
- Paginated listing with status filter, read-through Redis cache with
  invalidation on every write
- `/health` liveness, `/ready` readiness with a real database check,
  `/metrics` in Prometheus format
- Structured JSON logs with request IDs, OpenTelemetry tracing
  (console/OTLP, env-driven)
- Alembic migrations, Pydantic v2 validation, 39 automated tests

## Run it locally

The full stack — API, PostgreSQL, Redis, Prometheus, Grafana and Loki —
comes up with one command:

```bash
docker compose up --build
./scripts/healthcheck.sh
./scripts/smoke.sh
```

| Service    | URL                    |
| ---------- | ---------------------- |
| API docs   | http://localhost:8000/docs |
| Prometheus | http://localhost:9090  |
| Grafana    | http://localhost:3000  |
| Loki       | http://localhost:3100  |

The Grafana dashboard, Prometheus scrape config and alert rules are
provisioned from `observability/` — open Grafana and the Order Platform
dashboard is already there, with request rate, 5xx ratio, p95 latency,
orders by status and live JSON logs.

## Infrastructure — Terraform on AWS

`terraform/` provisions the whole landing zone:

- **VPC** across 3 AZs, public/private subnets, NAT, flow logs
- **EKS** 1.31 with managed node groups, control-plane logging, KMS
  envelope encryption for Secrets, OIDC provider for IRSA
- **RDS PostgreSQL 16** — private, Multi-AZ, KMS-encrypted, automated
  backups, master password managed by Secrets Manager
- **ElastiCache Redis 7** — TLS in transit, encryption at rest,
  automatic failover
- **S3** for artifacts — versioning, KMS, public access blocked,
  lifecycle rules; **ECR** with immutable tags and scan-on-push
- **IAM/IRSA** least privilege: the application role is pinned to its
  namespace and service account and can only reach its own S3 prefix

```bash
cd terraform
terraform init
terraform plan
```

## Delivery — Kubernetes + GitOps

`k8s/` is Kustomize: a hardened base (non-root, read-only root
filesystem, dropped capabilities, seccomp, NetworkPolicy, HPA,
PodDisruptionBudget, probes, resource limits) with `dev` and `prod`
overlays for replicas, resources, hosts and autoscaling ceilings.

`gitops/` is Argo CD app-of-apps with sync waves: the AppProject lands
first, the observability stack (kube-prometheus-stack) second, the
application last — automated sync with prune and self-heal, so the
cluster always matches this repository.

## Configuration — Ansible

`ansible/` configures hosts idempotently with three roles: `common`
(packages, deploy user, SSH hardening, fail2ban, unattended upgrades),
`docker` (Docker CE from the official repository, daemon log rotation
and live-restore) and `k8s_tools` (kubectl, Helm, Kustomize,
version-checked). Lint-clean at the production profile.

## Observability

- **Metrics:** `http_requests_total{method,route,status}` with bounded
  cardinality, latency histograms, `orders_created_total`,
  `order_status_transitions_total`, `orders_by_status`
- **Alerts:** app down, 5xx ratio warning/critical, p95 latency,
  orders stuck in `PENDING`, cancellation-rate spike — recording rules
  plus six alerts, validated with `promtool`
- **Logs:** structured JSON with request IDs, shipped to Loki
  (Promtail/Alloy configs included) or Elasticsearch (Filebeat config
  included) — same log format, either backend
- **Traces:** OpenTelemetry instrumentation on every request
- **Dashboards:** provisioned Grafana dashboard, eight panels, metrics
  and logs side by side

## Automation

- `scripts/healthcheck.sh` — probes `/health`, `/ready`, `/metrics`
  with retries
- `scripts/smoke.sh` — creates an order through the API and reads it back
- `scripts/backup.sh` — verified, gzipped `pg_dump` with rotation
- `scripts/deploy-local.sh` — builds the stack and blocks on health
- `scripts/ops_cli.py` — Python CLI for health checks and an
  orders-by-status report

## CI/CD

Every push runs six GitHub Actions jobs:

| Job           | What it proves                                             |
| ------------- | ---------------------------------------------------------- |
| `python`      | Ruff + 39 pytest tests                                     |
| `terraform`   | `fmt -check`, `init`, `validate`, tflint, Checkov          |
| `kubernetes`  | Kustomize build for dev/prod + kubeconform strict schemas  |
| `ansible`     | ansible-lint + playbook syntax check                       |
| `observability` | `promtool check` on config and rules, dashboard JSON     |
| `docker`      | Image build, Trivy scan, push to GHCR on `main`            |

## Repository layout

```
app/            FastAPI service, metrics, tracing, JSON logging
migrations/     Alembic schema migrations
tests/          39 tests: orders, idempotency, cache, metrics, CLI
terraform/      AWS: VPC, EKS, RDS, ElastiCache, S3, ECR, IAM, KMS
k8s/            Kustomize base + dev/prod overlays
gitops/         Argo CD app-of-apps, sync waves
ansible/        Roles: common, docker, k8s_tools
observability/  Prometheus, Grafana, Loki, Filebeat configs
scripts/        Bash operations + Python ops CLI
.github/        CI/CD pipeline
```

## Engineering decisions

- **Idempotency first.** Order creation is safe to retry: the key, the
  payload hash and the unique constraint make concurrent duplicates
  converge on one order.
- **Money in integer cents, totals on the server.** No floating point,
  no client-supplied totals.
- **Least privilege everywhere.** IRSA pinned to one service account,
  NetworkPolicy with an explicit egress allowlist, non-root containers
  with a read-only root filesystem.
- **GitOps as the deploy mechanism.** The cluster state is this
  repository; Argo CD reconciles it continuously.
- **Observability is part of the service.** Metrics, logs and traces
  ship with the code, and the alerts are validated like code.
