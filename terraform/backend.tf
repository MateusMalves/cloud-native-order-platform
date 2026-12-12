# Remote state (S3 + DynamoDB lock) is intentionally NOT enabled by default:
# this repository is validated with `terraform init -backend=false` and is
# never applied from CI. To use it for a real account:
#   1. Create the state bucket (versioned, encrypted, public access blocked)
#      and the lock table once, out of band (bootstrap stack / console).
#   2. Uncomment the block below and fill in your own values, or pass them
#      with `terraform init -backend-config=backend.hcl` (see backend.hcl.example).
#
# terraform {
#   backend "s3" {
#     bucket         = "REPLACE-ME-tfstate"
#     key            = "cloud-native-order-platform/terraform.tfstate"
#     region         = "eu-west-1"
#     dynamodb_table = "REPLACE-ME-tflock"
#     encrypt        = true
#   }
# }
