output "environment" {
  description = "Deployment environment these resources belong to. The prod overlay injector refuses anything but prod."
  value       = var.environment
}

output "app_namespace" {
  description = "Kubernetes namespace the IRSA trust policy is scoped to. The prod overlay injector requires orders-prod."
  value       = var.app_namespace
}

output "aws_region" {
  description = "Region everything was deployed to."
  value       = var.aws_region
}

output "vpc_id" {
  description = "VPC id."
  value       = aws_vpc.main.id
}

output "private_subnet_ids" {
  description = "Private subnet ids (EKS nodes, RDS, Redis)."
  value       = aws_subnet.private[*].id
}

output "public_subnet_ids" {
  description = "Public subnet ids (load balancers, NAT)."
  value       = aws_subnet.public[*].id
}

output "eks_cluster_name" {
  description = "EKS cluster name (aws eks update-kubeconfig --name <this>)."
  value       = aws_eks_cluster.main.name
}

output "eks_cluster_endpoint" {
  description = "EKS API server endpoint."
  value       = aws_eks_cluster.main.endpoint
}

output "eks_oidc_provider_arn" {
  description = "OIDC provider ARN backing IRSA."
  value       = aws_iam_openid_connect_provider.eks.arn
}

output "app_iam_role_arn" {
  description = "IRSA role ARN -- set this as the eks.amazonaws.com/role-arn annotation on the app ServiceAccount."
  value       = aws_iam_role.app.arn
}

output "rds_endpoint" {
  description = "PostgreSQL endpoint (host:port), private only."
  value       = aws_db_instance.main.endpoint
}

output "rds_master_secret_arn" {
  description = "Secrets Manager ARN holding the RDS master credentials (managed/rotated by RDS)."
  value       = try(aws_db_instance.main.master_user_secret[0].secret_arn, null)
}

output "redis_primary_endpoint" {
  description = "Redis primary endpoint (TLS, port 6379), private only."
  value       = aws_elasticache_replication_group.main.primary_endpoint_address
}

output "artifacts_bucket" {
  description = "S3 artifacts bucket name."
  value       = aws_s3_bucket.artifacts.bucket
}

output "app_config_secret_arn" {
  description = "Secrets Manager ARN of the app-config secret (REDIS_URL + SECRET_KEY) synced by External Secrets Operator."
  value       = aws_secretsmanager_secret.app_config.arn
}

output "app_config_secret_name" {
  description = "Name of the app-config secret; the prod ExternalSecret references this key."
  value       = aws_secretsmanager_secret.app_config.name
}

output "ecr_repository_url" {
  description = "ECR repository URL for the application image."
  value       = aws_ecr_repository.app.repository_url
}
