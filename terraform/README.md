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
cp terraform.tfvars.example terraform.tfvars   # adjust values
cp backend.hcl.example backend.hcl             # after bootstrapping state bucket/lock table
terraform init -backend-config=backend.hcl
terraform plan
terraform apply   # manual, reviewed -- not automated here
aws eks update-kubeconfig --region eu-west-1 --name order-platform-dev
```

Then set the `app_iam_role_arn` output as the
`eks.amazonaws.com/role-arn` annotation on the app ServiceAccount
(see `../k8s/base/serviceaccount.yaml`).
