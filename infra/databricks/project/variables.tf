variable "env" {
  description = "Environment to deploy (Makefile: ENV)."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be dev, staging or prod."
  }
}

variable "domain" {
  type        = string
  description = "Data domain in snake_case (Makefile: TF_VAR_domain); names the catalog, groups and scopes."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.domain))
    error_message = "domain must be lower snake_case, for example supply_chain."
  }
}

variable "project" {
  type        = string
  description = "Project name in snake_case (Makefile: TF_VAR_project); names the service principals, the context App and its restart job."

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]*$", var.project))
    error_message = "project must be lower snake_case, for example stockout_radar."
  }
}

variable "jobs_root" {
  description = "Folder that holds platform.yml and jobs/<name>/settings.yml; empty means this repository's root. The jobs repo's deploy passes its own checkout."
  type        = string
  default     = ""
}

variable "platform_version" {
  description = "Platform release (for example 2.1.0) whose wheel the context App's daily restart job installs. Empty means no restart job. The jobs repo's deploy passes its pin; only staging has the App."
  type        = string
  default     = ""

  validation {
    condition     = var.platform_version == "" || can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.platform_version))
    error_message = "platform_version must be empty or look like 2.1.0."
  }
}

locals {
  catalog = "${var.env}_${var.domain}"
  is_dev  = var.env == "dev"
}
