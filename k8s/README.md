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
Secret (deleted by the prod overlay -- External Secrets Operator creates
the real one from AWS Secrets Manager), Deployment (probes on `/health`
and `/ready`, resource requests/limits, non-root, read-only root
filesystem, dropped capabilities), Service, Ingress (nginx, TLS), HPA
(CPU + memory), PodDisruptionBudget, NetworkPolicy (ingress only from
ingress-nginx/monitoring; egress only DNS, PostgreSQL, Redis, HTTPS --
instance metadata endpoint excluded), ServiceMonitor and PrometheusRule
(Prometheus Operator CRDs required).
