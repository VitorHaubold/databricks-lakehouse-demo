# Bucket and region come from `terraform init -backend-config=bucket=... -backend-config=region=...`.
terraform {
  backend "s3" {
    key          = "aws/main.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}
