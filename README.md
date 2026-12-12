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
- Paginated listing with status filter, generation-versioned Redis
  cache: invalidation bumps the generation, so a slow reader can never
  repopulate a stale payload after a concurrent update
- `/health` liveness, `/ready` readiness with a real database check,
  `/metrics` in Prometheus format
- Structured JSON logs with request IDs, OpenTelemetry tracing
  (console/OTLP, env-driven)
- Alembic migrations, Pydantic v2 validation, 46 automated tests
- Production fails fast: `APP_ENV=prod` refuses to start without a
  PostgreSQL `DATABASE_URL` and a `REDIS_URL` -- no silent SQLite or
  cache-disabled fallback when a Secret goes missing

## Run it locally

The full stack — API, PostgreSQL, Redis, Prometheus, Grafana and Loki —
comes up with one command. A one-shot `migrate` service applies the
Alembic migrations before the API starts; the API image itself only
serves, exactly like in Kubernetes:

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
  envelope encryption for Secrets, OIDC provider for IRSA; the API
  endpoint is private-only by default, public access is an explicit
  CIDR allowlist (and `0.0.0.0/0` is rejected in prod)
- **RDS PostgreSQL 16** — private, Multi-AZ, KMS-encrypted, automated
  backups, master password managed by Secrets Manager
- **ElastiCache Redis 7** — TLS in transit, encryption at rest,
  automatic failover
- **S3** for artifacts — versioning, KMS, public access blocked,
  lifecycle rules; **ECR** with immutable tags and scan-on-push
- **IAM/IRSA** least privilege: the application role is pinned to its
  namespace and service account, reaches only its own S3 prefix, and
  reads exactly two Secrets Manager secrets for External Secrets
  Operator
- **Secrets Manager** app-config secret: `REDIS_URL` built from the
  ElastiCache endpoint and AUTH token, plus the app `SECRET_KEY`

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
Schema migrations run once per release as an Argo CD PreSync Job; API
pods only serve. The `order-platform-secrets` Secret is required, never
optional: dev ships a clearly-marked demo Secret; in prod, secret
provisioning is a separate GitOps Application (sync-wave 1, with a
PostSync gate that waits until the Secret exists) and External Secrets
Operator syncs the real one from AWS Secrets Manager —
`DATABASE_URL` templated in-cluster from the RDS-managed master secret
(the password never touches Terraform state or Git), `REDIS_URL` and
`SECRET_KEY` from the Terraform-managed app-config secret.

Image tags meet the pipeline: CI publishes `latest` + the commit SHA
on `main`, and a version tag exactly once from a git tag (`v*`) --
never overwritten by later main builds. Dev tracks `latest` with
`imagePullPolicy: Always`; prod pins an immutable digest
(`digest` in the prod overlay), so promoting a build is replacing
that digest with the one CI pushed, and rollback is reverting it.

Provisioning prod is the same shape — a scripted promotion, never a
hand-edited ARN. The prod overlays ship with unmistakable placeholders
(`REPLACE-ME-...`, account `111122223333`) because the real values only
exist after Terraform runs in a real account, and this repository never
commits a fabricated one:

```bash
cp terraform/prod.tfvars.example terraform/prod.tfvars  # review it
terraform -chdir=terraform apply -var-file=prod.tfvars
terraform -chdir=terraform output -json > /tmp/tf-outputs.json
python scripts/inject_terraform_outputs.py --outputs /tmp/tf-outputs.json
python scripts/inject_terraform_outputs.py --check   # promotion gate
git commit -am "Promote prod overlays to provisioned AWS resources"
```

The variable defaults are dev (`environment = "dev"`,
`app_namespace = "orders-dev"`), so the prod flow always passes
`-var-file=prod.tfvars` (`environment = "prod"`,
`app_namespace = "orders-prod"`) — and the injector refuses outputs
from any other environment, so a bare dev apply can never inject dev
ARNs into the prod overlays. It writes `rds_master_secret_arn`,
`app_config_secret_name`, `app_iam_role_arn`, `artifacts_bucket` and
`aws_region` (ConfigMap and SecretStore alike) into the prod /
prod-secrets overlays and fails loudly if an output is missing. The
`--check` gate exits 2 while any placeholder survives (1 is an
execution error); it runs at
promotion time (and in CI against an injected fixture, proving the
gate), deliberately not as a blocking check on every push — `main`
legitimately carries placeholders until an environment is provisioned.
Once the promotion commit lands, Argo CD syncs secret provisioning
(wave 1, gated on the Secret existing) and then the application
(wave 2).

`gitops/` is Argo CD app-of-apps with sync waves: the AppProject lands
first, the observability stack (kube-prometheus-stack) and External
Secrets Operator second, secret provisioning third (gated on the
Secret actually existing), the application last — automated sync with
prune and self-heal, so the cluster always matches this repository.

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
- `scripts/inject_terraform_outputs.py` — injects Terraform outputs
  into the prod overlays; `--check` is the promotion gate

## CI/CD

Every push runs six GitHub Actions jobs:

| Job           | What it proves                                             |
| ------------- | ---------------------------------------------------------- |
| `python`      | Ruff check + format (blocking) + 54 pytest tests           |
| `terraform`   | `fmt -check`, `init`, `validate`, tflint, Checkov (blocking) |
| `kubernetes`  | Kustomize build for dev/prod + kubeconform strict schemas  |
| `ansible`     | ansible-lint + playbook syntax check                       |
| `observability` | `promtool check` on config and rules, dashboard JSON     |
| `docker`      | Image build, Trivy gate on fixable HIGH/CRITICAL, push to GHCR (`latest` + SHA on `main`, version tag from git tag `v*`) |

## Repository layout

```
app/            FastAPI service, metrics, tracing, JSON logging
migrations/     Alembic schema migrations
tests/          48 tests: orders, idempotency, cache race, prod fail-fast, metrics, CLI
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
- **Migrations are a release step, not a startup side effect.** One
  PreSync Job per release; replicas never race Alembic.
- **Secrets flow one way.** Terraform outputs become Secrets Manager
  entries, External Secrets Operator syncs them into the cluster, pods
  require them, and prod config validation fails fast without them.
- **CI gates are gates.** Ruff format, Checkov and Trivy (fixable
  HIGH/CRITICAL) all fail the pipeline; the few Checkov skips are
  justified inline next to the resources.
- **Observability is part of the service.** Metrics, logs and traces
  ship with the code, and the alerts are validated like code.
