variable "github_repository" {
  type        = string
  description = "GitHub repository as <owner>/<name>; trusted by the role and used in the Repo tag."

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must look like <owner>/<name>."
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
