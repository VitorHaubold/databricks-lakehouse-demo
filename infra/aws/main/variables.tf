variable "github_repository" {
  type        = string
  description = "GitHub repository as <owner>/<name>; trusted by the role and used in the Repo tag."

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must look like <owner>/<name>."
  }
}

variable "github_oidc_subject_prefix" {
  type        = string
  default     = ""
  description = "OIDC sub prefix GitHub uses for the repository; empty means repo:<github_repository>. Repos with immutable subjects use repo:<owner>@<owner_id>/<name>@<repo_id> (gh api repos/<owner>/<name>/actions/oidc/customization/sub)."

  validation {
    condition     = var.github_oidc_subject_prefix == "" || can(regex("^repo:[^:]+$", var.github_oidc_subject_prefix))
    error_message = "github_oidc_subject_prefix must be empty or look like repo:<owner>@<id>/<name>@<id> (no colon after repo:)."
  }
}

variable "github_extra_oidc_subject_prefixes" {
  type        = list(string)
  default     = []
  description = "OIDC sub prefixes of further repositories whose staging and prod environments the role trusts (the jobs repo). Each looks like repo:<owner>/<name>, or repo:<owner>@<owner_id>/<name>@<repo_id> for immutable subjects."

  validation {
    condition     = alltrue([for p in var.github_extra_oidc_subject_prefixes : can(regex("^repo:[^:]+$", p))])
    error_message = "Each github_extra_oidc_subject_prefixes entry must look like repo:<owner>/<name> (no colon after repo:)."
  }
}

variable "alert_email" {
  type        = string
  description = "Email address that receives the budget alerts."
}

variable "create_github_oidc_provider" {
  type        = bool
  default     = true
  description = "Set to false when the account already has the GitHub OIDC provider; it is then looked up instead."
}

variable "state_bucket" {
  type        = string
  description = "Name of the Terraform state bucket (TF_STATE_BUCKET); the role may read it."
}

variable "project" {
  type        = string
  description = "Project name in snake_case (Makefile: TF_VAR_project); AWS names use it with dashes."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.project))
    error_message = "project must be lower snake_case, for example stockout_radar."
  }
}

locals {
  slug = replace(var.project, "_", "-")
}
