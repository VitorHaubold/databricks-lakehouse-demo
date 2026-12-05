# Bucket and region come from `terraform init -backend-config=bucket=... -backend-config=region=...`.
# The key comes from `-backend-config=key=databricks/domains/<domain>.tfstate` (one state per
# domain; `make tf-plan-domain` reads the domain from the jobs root's platform.yml).
# The AWS credentials come from AWS_PROFILE.
terraform {
  backend "s3" {
    use_lockfile = true
    encrypt      = true
  }
}
