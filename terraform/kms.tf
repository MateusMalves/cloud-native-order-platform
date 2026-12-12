# One customer-managed key for EKS secrets, RDS, ElastiCache and S3.
# Rotation is on; the default key policy (account root) is kept deliberately
# simple for a portfolio stack -- scope it per-service in a real account.
resource "aws_kms_key" "main" {
  description             = "${local.name_prefix} encryption key (EKS secrets, RDS, Redis, S3)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "main" {
  name          = "alias/${local.name_prefix}"
  target_key_id = aws_kms_key.main.key_id
}
