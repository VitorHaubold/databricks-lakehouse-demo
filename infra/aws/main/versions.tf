terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

# Region comes from AWS_REGION and credentials from AWS_PROFILE.
provider "aws" {
  default_tags {
    tags = {
      Project   = "stockout-radar"
      ManagedBy = "terraform"
      Repo      = var.github_repository
    }
  }
}

data "aws_caller_identity" "current" {}
