# GitOps (Argo CD, app-of-apps)

```
bootstrap/root-application.yaml   <- applied once by hand (kubectl apply -n argocd)
        |  renders
overlays/{dev,prod}               <- Kustomize overlays patching the Applications
        |  render
base/  AppProject (wave -1)
       observability Application (wave 0, path: observability/, ns: monitoring)
       order-platform Application (wave 1, path: k8s/overlays/<env>)
```

Every Application uses automated sync with `prune` + `selfHeal`,
`CreateNamespace`, server-side apply and bounded retry with backoff.
Sync waves guarantee the Prometheus Operator CRDs exist before the app's
ServiceMonitor/PrometheusRule are applied. The AppProject restricts
source repos, destination namespaces and cluster-scoped resources.

Bootstrap a cluster (Argo CD already installed in the `argocd` namespace):

```bash
kubectl apply -n argocd -f gitops/bootstrap/root-application.yaml
# dev cluster: edit spec.source.path to gitops/overlays/dev first
```
