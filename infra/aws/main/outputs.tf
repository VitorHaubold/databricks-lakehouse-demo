output "role_arn" {
  description = "Role GitHub Actions assumes; add it as the GitHub secret AWS_ROLE_ARN."
  value       = aws_iam_role.github_actions.arn
}
