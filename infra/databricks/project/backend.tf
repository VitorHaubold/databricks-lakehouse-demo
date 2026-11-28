# Bucket and region come from `terraform init -backend-config=bucket=... -backend-config=region=...`.
# The key comes from `-backend-config=key=databricks/project/<env>.tfstate` (one state per environment).
# The AWS credentials come from AWS_PROFILE.
terraform {
  backend "s3" {
    use_lockfile = true
    encrypt      = true
  }
}
