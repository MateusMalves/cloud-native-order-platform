# GitOps (Argo CD, app-of-apps)

```
bootstrap/root-application.yaml   <- applied once by hand (kubectl apply -n argocd)
        |  renders
overlays/{dev,prod}               <- Kustomize overlays patching the Applications
        |  render
base/  AppProject (wave -1)
       observability Application (wave 0, kube-prometheus-stack, ns: monitoring)
       external-secrets Application (wave 0, ESO chart + CRDs, ns: external-secrets)
       order-platform-secrets Application (wave 1, path: k8s/overlays/prod-secrets)
       order-platform Application (wave 2, path: k8s/overlays/<env>)
```

Every Application uses automated sync with `prune` + `selfHeal`,
`CreateNamespace`, server-side apply and bounded retry with backoff.
Sync waves guarantee the Prometheus Operator and External Secrets CRDs
exist before anything consumes them. Secret provisioning is its own
Application (wave 1): it owns the namespace, the app ServiceAccount,
the SecretStore and the ExternalSecret, and its PostSync wait Job only
completes once ESO has written `order-platform-secrets`. The
application (wave 2) starts after that, so on a fresh install its
PreSync migration Job -- which mounts that Secret -- never runs before
the Secret exists. Inside the app sync, the migration Job runs as a
PreSync hook before the Deployment rolls. Dev deletes the secrets
Application (it uses the base demo Secret). Every Application carries
the `resources-finalizer.argocd.argoproj.io` finalizer, so deleting an
Application cascades to its managed resources. The AppProject restricts
source repos, destination namespaces and cluster-scoped resources.

Bootstrap a cluster (Argo CD already installed in the `argocd` namespace):

```bash
kubectl apply -n argocd -f gitops/bootstrap/root-application.yaml
# dev cluster: edit spec.source.path to gitops/overlays/dev first
```

## Promoting prod (Terraform outputs -> overlays)

The prod overlays carry placeholders (`REPLACE-ME-...`) until an
environment is provisioned. Promotion is scripted, in this order:

```bash
cp terraform/prod.tfvars.example terraform/prod.tfvars  # review it
terraform -chdir=terraform apply -var-file=prod.tfvars
terraform -chdir=terraform output -json > /tmp/tf-outputs.json
python scripts/inject_terraform_outputs.py --outputs /tmp/tf-outputs.json
python scripts/inject_terraform_outputs.py --check
git commit -am "Promote prod overlays to provisioned AWS resources"
```

The defaults are dev, so prod always applies with
`-var-file=prod.tfvars`; the injector refuses non-prod outputs. Argo CD
then syncs `order-platform-secrets` (wave 1; its PostSync gate waits
for the Secret) before the application (wave 2). The `--check` gate
(exit 2) blocks a promotion that still contains placeholders; it is not a
per-push CI gate, because `main` carries placeholders by design until
provisioning happens. CI instead proves the gate against a fixture.
