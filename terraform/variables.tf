variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "eu-west-1"
}

variable "project_name" {
  description = "Short project name used as a prefix for resource names."
  type        = string
  default     = "order-platform"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.project_name))
    error_message = "project_name must be lowercase alphanumeric/hyphen, 3-31 chars."
  }
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.40.0.0/16"
}

variable "az_count" {
  description = "Number of availability zones to spread subnets across."
  type        = number
  default     = 3

  validation {
    condition     = var.az_count >= 2 && var.az_count <= 4
    error_message = "az_count must be between 2 and 4 (EKS/RDS need at least 2 AZs)."
  }
}

variable "single_nat_gateway" {
  description = "Use one shared NAT gateway (cheaper, dev) instead of one per AZ (HA, prod)."
  type        = bool
  default     = true
}

variable "cluster_version" {
  description = "Kubernetes version for the EKS control plane."
  type        = string
  default     = "1.31"
}

variable "cluster_endpoint_public_access" {
  description = "Expose the EKS API endpoint publicly (allowlisted by cluster_endpoint_public_access_cidrs). Default false: private access only, e.g. via VPN/bastion."
  type        = bool
  default     = false
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint when cluster_endpoint_public_access is true. Must be non-empty then; in prod, 0.0.0.0/0 is rejected by a precondition on the cluster."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for cidr in var.cluster_endpoint_public_access_cidrs : can(cidrhost(cidr, 0))])
    error_message = "cluster_endpoint_public_access_cidrs must contain valid CIDR blocks."
  }
}

variable "node_instance_types" {
  description = "EC2 instance types for the managed node group."
  type        = list(string)
  default     = ["t3.large"]
}

variable "node_desired_size" {
  description = "Desired number of worker nodes."
  type        = number
  default     = 2
}

variable "node_min_size" {
  description = "Minimum number of worker nodes."
  type        = number
  default     = 2
}

variable "node_max_size" {
  description = "Maximum number of worker nodes (cluster-autoscaler ceiling)."
  type        = number
  default     = 6
}

variable "node_capacity_type" {
  description = "ON_DEMAND or SPOT for the managed node group."
  type        = string
  default     = "ON_DEMAND"

  validation {
    condition     = contains(["ON_DEMAND", "SPOT"], var.node_capacity_type)
    error_message = "node_capacity_type must be ON_DEMAND or SPOT."
  }
}

variable "app_namespace" {
  description = "Kubernetes namespace the application runs in (IRSA trust policy). Match the Kustomize overlay: orders-dev / orders-prod."
  type        = string
  default     = "orders-dev"
}

variable "app_service_account" {
  description = "Kubernetes ServiceAccount the application runs as (used by the IRSA trust policy)."
  type        = string
  default     = "order-platform"
}

variable "db_instance_class" {
  description = "RDS instance class for PostgreSQL."
  type        = string
  default     = "db.t4g.medium"
}

variable "db_allocated_storage" {
  description = "Initial RDS storage in GiB (gp3, autoscaling up to db_max_allocated_storage)."
  type        = number
  default     = 50
}

variable "db_max_allocated_storage" {
  description = "Storage autoscaling ceiling in GiB. 0 disables autoscaling."
  type        = number
  default     = 200
}

variable "db_name" {
  description = "Initial PostgreSQL database name."
  type        = string
  default     = "orders"
}

variable "db_username" {
  description = "PostgreSQL master username. The password is generated and rotated by RDS in Secrets Manager."
  type        = string
  default     = "orders_admin"
}

variable "db_multi_az" {
  description = "Run RDS with a synchronous standby in another AZ."
  type        = bool
  default     = true
}

variable "db_backup_retention_days" {
  description = "Automated backup retention window in days."
  type        = number
  default     = 7
}

variable "db_deletion_protection" {
  description = "Protect the RDS instance from accidental deletion."
  type        = bool
  default     = true
}

variable "redis_node_type" {
  description = "ElastiCache node type for Redis."
  type        = string
  default     = "cache.t4g.small"
}

variable "redis_num_cache_clusters" {
  description = "Number of Redis nodes (1 primary + replicas). Automatic failover and Multi-AZ are always on, so at least 2."
  type        = number
  default     = 2

  validation {
    condition     = var.redis_num_cache_clusters >= 2
    error_message = "redis_num_cache_clusters must be >= 2 (automatic failover / Multi-AZ)."
  }
}

variable "app_secret_key" {
  description = "Application SECRET_KEY, stored in the app-config secret in Secrets Manager and synced to the cluster by External Secrets Operator. Inject from a secret store / CI secret, never commit it. Required in prod."
  type        = string
  default     = ""
  sensitive   = true
}

variable "redis_auth_token" {
  description = "Optional Redis AUTH token. Leave null for dev; inject from a secret store in prod, never commit it."
  type        = string
  default     = null
  sensitive   = true
}

variable "tags" {
  description = "Extra tags merged into every resource."
  type        = map(string)
  default     = {}
}
