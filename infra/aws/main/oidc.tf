locals {
  github_oidc_url = "https://token.actions.githubusercontent.com"
  # GitHub's default sub starts with repo:<owner>/<name>; a repository with immutable subjects
  # uses repo:<owner>@<owner_id>/<name>@<repo_id> instead.
  github_sub_prefix = coalesce(var.github_oidc_subject_prefix, "repo:${var.github_repository}")
  oidc_provider_arn = (
    var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url            = local.github_oidc_url
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1

  url = local.github_oidc_url
}

resource "aws_iam_role" "github_actions" {
  name                 = "stockout-radar-github-actions"
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = local.oidc_provider_arn }
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        }
        StringLike = {
          "token.actions.githubusercontent.com:sub" = [
            "${local.github_sub_prefix}:pull_request",
            "${local.github_sub_prefix}:ref:refs/heads/main",
            "${local.github_sub_prefix}:environment:staging",
            "${local.github_sub_prefix}:environment:prod",
          ]
        }
      }
    }]
  })
}

# State access only: read state, and manage the lock objects.
resource "aws_iam_role_policy" "state_access" {
  name = "terraform-state-access"
  role = aws_iam_role.github_actions.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = "arn:aws:s3:::${var.state_bucket}"
      },
      {
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "arn:aws:s3:::${var.state_bucket}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "arn:aws:s3:::${var.state_bucket}/*.tflock"
      },
    ]
  })
}
