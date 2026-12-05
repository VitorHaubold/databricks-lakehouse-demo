variable "github_repository" {
  type        = string
  description = "GitHub repository as <owner>/<name> of the platform repo; used in the Repo tag."

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must look like <owner>/<name>."
  }
}

variable "alert_email" {
  type        = string
  description = "Email address that receives the budget alerts."
}

variable "platform_name" {
  type        = string
  description = "Platform name in snake_case (Makefile: TF_VAR_platform_name); AWS names use it with dashes."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.platform_name))
    error_message = "platform_name must be lower snake_case, for example lakehouse_platform."
  }
}

locals {
  slug = replace(var.platform_name, "_", "-")
}
