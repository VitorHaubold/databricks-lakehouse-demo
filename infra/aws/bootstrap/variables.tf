variable "github_repository" {
  type        = string
  description = "GitHub repository as <owner>/<name>; used in the Repo tag."

  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repository))
    error_message = "github_repository must look like <owner>/<name>."
  }
}
