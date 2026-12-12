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
optional). In prod it is provisioned by a separate GitOps unit,
`overlays/prod-secrets` (namespace, app ServiceAccount, SecretStore,
ExternalSecret, plus a PostSync wait Job), synced at wave 1 -- before
the application at wave 2 -- so the PreSync migration Job never runs
before the Secret exists, including on a fresh install. External
Secrets Operator syncs AWS Secrets Manager into the real Secret --
`DATABASE_URL` templated from the RDS-managed master secret (set its
ARN from the `rds_master_secret_arn` Terraform output),
`REDIS_URL`/`SECRET_KEY` from the Terraform-managed
`order-platform-prod/app-config` secret. The prod overlay deletes the
demo Secret, namespace and ServiceAccount from the base (the secrets
unit owns the latter two). The app also fails fast on `APP_ENV=prod`
without PostgreSQL + Redis.

Images: CI publishes `latest` + commit SHA on `main`, and a version
tag exactly once from a git tag (`v*`) -- never overwritten by later
main builds. Dev tracks `latest` with `imagePullPolicy: Always`. Prod
pins an immutable digest (`digest` in the prod overlay); promoting
a build is replacing that digest with the one CI pushed for the
commit, and rollback is reverting the line.
