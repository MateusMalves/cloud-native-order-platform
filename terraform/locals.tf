locals {
  name_prefix = "${var.project_name}-${var.environment}"

  common_tags = merge(
    {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Repository  = "cloud-native-order-platform"
    },
    var.tags,
  )

  nat_gateway_count = var.single_nat_gateway ? 1 : var.az_count
}
