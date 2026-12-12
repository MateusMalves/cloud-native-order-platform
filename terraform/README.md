# Terraform — AWS infrastructure

Provisions (when someone with an AWS account chooses to apply it):
VPC with public/private subnets across 3 AZs + NAT, EKS cluster with a
managed node group and IRSA (OIDC), RDS PostgreSQL 16 (private, KMS
encrypted, automated backups, master password managed by Secrets Manager),
ElastiCache Redis 7 (TLS + at-rest encryption, automatic failover), an S3
artifacts bucket (versioning, KMS, public access blocked), an ECR
repository (immutable tags, scan on push) and a least-privilege IRSA role
for the application pod.

## Safety / cost

This stack is **never applied from this repository's CI**. CI runs only
`terraform fmt -check`, `terraform init -backend=false` and
`terraform validate`. Applying it for real creates billable resources
(EKS, NAT gateways, RDS, ElastiCache).

## Usage (real account)

```bash
cp backend.hcl.example backend.hcl             # after bootstrapping state bucket/lock table
terraform init -backend-config=backend.hcl
# dev (defaults are dev: environment=dev, app_namespace=orders-dev):
cp terraform.tfvars.example terraform.tfvars   # adjust values
terraform plan
terraform apply   # manual, reviewed -- not automated here
aws eks update-kubeconfig --region eu-west-1 --name order-platform-dev
# prod: never a bare apply -- the defaults would provision dev and the
# overlay injector would (rightly) refuse the outputs.
cp prod.tfvars.example prod.tfvars             # environment=prod, app_namespace=orders-prod
terraform -chdir=. apply -var-file=prod.tfvars
```

Then wire the outputs into the cluster manifests:

- `app_iam_role_arn` -> the `eks.amazonaws.com/role-arn` annotation on
  the app ServiceAccount (`../k8s/base/serviceaccount.yaml`). The same
  role lets External Secrets Operator read the app-config secret and
  the RDS master secret -- nothing else.
- `rds_master_secret_arn` -> the `key` of the DB_* entries in
  `../k8s/overlays/prod-secrets/externalsecret.yaml`. ESO templates
  `DATABASE_URL` from it in-cluster; the password never enters
  Terraform state.
- `app_config_secret_name` (`order-platform-<env>/app-config`) already
  matches the ExternalSecret; it carries `REDIS_URL` (built from the
  ElastiCache endpoint + AUTH token) and `SECRET_KEY`. In prod,
  `app_secret_key` and `redis_auth_token` must be injected from a
  secret store -- a precondition enforces it.
- `artifacts_bucket` -> `S3_ARTIFACTS_BUCKET` in the ConfigMap.

The EKS API endpoint is private-only by default
(`cluster_endpoint_public_access = false`). Enabling public access
requires an explicit CIDR allowlist, and `0.0.0.0/0` is rejected when
`environment = "prod"`.
