variable "env" {
  description = "Environment to deploy (Makefile: ENV)."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.env)
    error_message = "env must be dev, staging or prod."
  }
}

variable "jobs_root" {
  description = "Folder that holds jobs/<name>/settings.yml; empty means this repository's root. The jobs repo's deploy passes its own checkout."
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
  catalog = "${var.env}_supply_chain"
  is_dev  = var.env == "dev"
}
