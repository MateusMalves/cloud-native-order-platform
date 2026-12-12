# --- Application configuration secret ----------------------------------------
# The bridge between Terraform outputs and the pod environment:
#
#   RDS master secret (managed/rotated by RDS) --+
#                                                +-> ExternalSecret
#   this app-config secret (Redis URL built      |   (k8s/overlays/prod)
#   from the ElastiCache endpoint + AUTH token,  |        |
#   app SECRET_KEY) -----------------------------+        v
#                                              Kubernetes Secret
#                                              order-platform-secrets
#                                              (DATABASE_URL, REDIS_URL,
#                                               SECRET_KEY)
#
# The database password never passes through Terraform state: ESO reads it
# from the RDS-managed secret and templates DATABASE_URL in-cluster.
resource "aws_secretsmanager_secret" "app_config" {
  #checkov:skip=CKV2_AWS_57:Rotation of REDIS_URL/SECRET_KEY requires coordinated ElastiCache AUTH-token and app rollout; a Lambda rotator that only rewrites this secret would desync the cache credential. Rotate by updating redis_auth_token/app_secret_key and re-applying.
  name                    = "${local.name_prefix}/app-config"
  description             = "Order platform runtime config synced by External Secrets Operator"
  kms_key_id              = aws_kms_key.main.arn
  recovery_window_in_days = var.environment == "prod" ? 30 : 7

  tags = {
    Name = "${local.name_prefix}-app-config"
  }
}

resource "aws_secretsmanager_secret_version" "app_config" {
  secret_id = aws_secretsmanager_secret.app_config.id
  secret_string = jsonencode({
    REDIS_URL  = var.redis_auth_token != null ? "rediss://:${urlencode(var.redis_auth_token)}@${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0" : "rediss://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
    SECRET_KEY = var.app_secret_key
  })

  lifecycle {
    precondition {
      condition     = var.environment != "prod" || (var.app_secret_key != "" && var.redis_auth_token != null)
      error_message = "In prod, app_secret_key and redis_auth_token must be injected (from a secret store, never committed) so the app-config secret is complete."
    }
  }
}
