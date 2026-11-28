output "bucket_name" {
  description = "Terraform state bucket; copy into .env as TF_STATE_BUCKET."
  value       = aws_s3_bucket.state.bucket
}
