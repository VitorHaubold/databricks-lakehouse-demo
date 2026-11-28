# Bucket and region come from `terraform init -backend-config=bucket=... -backend-config=region=...`.
# The AWS credentials come from AWS_PROFILE.
terraform {
  backend "s3" {
    key          = "databricks/platform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}
