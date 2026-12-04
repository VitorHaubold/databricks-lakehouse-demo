variable "github_repository" {
  type        = string
  description = "GitHub repository as <owner>/<name>; used in the Repo tag."

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must look like <owner>/<name>."
  }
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
