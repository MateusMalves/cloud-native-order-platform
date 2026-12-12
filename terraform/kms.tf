# One customer-managed key for EKS secrets, RDS, ElastiCache, S3 and
# Secrets Manager. Rotation is on; the explicit key policy below mirrors
# the AWS default (account root administers the key, IAM policies grant
# usage), so grants stay visible in code instead of implicit.
resource "aws_kms_key" "main" {
  description             = "${local.name_prefix} encryption key (EKS secrets, RDS, Redis, S3)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_key_policy" "main" {
  key_id = aws_kms_key.main.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "EnableIAMPoliciesForAccount"
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
      Action    = "kms:*"
      Resource  = "*"
    }]
  })
}

resource "aws_kms_alias" "main" {
  name          = "alias/${local.name_prefix}"
  target_key_id = aws_kms_key.main.key_id
}
