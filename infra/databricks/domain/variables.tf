variable "jobs_root" {
  type        = string
  description = "Absolute path of the domain's jobs repo, which holds platform.yml (Makefile: JOBS_ROOT)."

  validation {
    condition     = fileexists("${var.jobs_root}/platform.yml")
    error_message = "jobs_root must hold a platform.yml."
  }
}

locals {
  # The domain's platform.yml; lakehouse.generate reads (and checks) the same file.
  settings  = yamldecode(file("${var.jobs_root}/platform.yml"))
  domain    = local.settings.domain
  project   = local.settings.project
  has_app   = can(local.settings.app)
  app_marts = local.has_app ? local.settings.app.marts : []

  envs   = ["dev", "staging", "prod"]
  robots = ["staging", "prod"]
  layers = ["bronze", "silver", "gold", "ops"]
}
