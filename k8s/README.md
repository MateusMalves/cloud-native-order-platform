# Kubernetes (Kustomize)

`base/` is environment-agnostic; `overlays/dev` and `overlays/prod` carry
namespace, replicas, resources, image tag, ingress host and HPA bounds.

```bash
kustomize build k8s/overlays/dev
kustomize build k8s/overlays/prod
kubectl apply -k k8s/overlays/dev   # or let Argo CD do it (see ../gitops)
```

Base includes: Namespace (Pod Security baseline/restricted), ServiceAccount
with an IRSA annotation placeholder, ConfigMap, a clearly-marked demo
Secret, a migration Job (Argo CD PreSync hook -- migrations run once per
release, API pods only serve), Deployment (probes on `/health`
and `/ready`, resource requests/limits, non-root, read-only root
filesystem, dropped capabilities), Service, Ingress (nginx, TLS), HPA
(CPU + memory), PodDisruptionBudget, NetworkPolicy (ingress only from
ingress-nginx/monitoring; egress only DNS, PostgreSQL, Redis, HTTPS --
instance metadata endpoint excluded), ServiceMonitor and PrometheusRule
(Prometheus Operator CRDs required).

The `order-platform-secrets` Secret is required (`secretRef` is not
optional). The prod overlay deletes the demo Secret and adds a
SecretStore + ExternalSecret: External Secrets Operator syncs AWS
Secrets Manager into the real Secret -- `DATABASE_URL` templated from
the RDS-managed master secret (set its ARN from the
`rds_master_secret_arn` Terraform output), `REDIS_URL`/`SECRET_KEY`
from the Terraform-managed `order-platform-prod/app-config` secret.
The app also fails fast on `APP_ENV=prod` without PostgreSQL + Redis.

Images: CI publishes `latest` (dev overlay), the commit SHA and
`v0.1.0` (base/prod). Promote a build by setting the prod overlay
`newTag` to its SHA or pinning a digest.
