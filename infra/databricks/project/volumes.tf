# Managed volumes: Free Edition has no external locations to point at.
locals {
  jobs_root = var.jobs_root == "" ? local.repo_root : var.jobs_root

  # Outside dev, one landing volume per jobs/ folder with `landing_volume: true` in its
  # settings.yml (its description). In dev the engineer creates a job's volume by hand (dev is
  # theirs to shape), so Terraform never collides with it.
  job_volumes = {
    for f in fileset(local.jobs_root, "jobs/*/settings.yml") :
    basename(dirname(f)) => yamldecode(file("${local.jobs_root}/${f}"))
    if !local.is_dev && !startswith(basename(dirname(f)), "_") && try(yamldecode(file("${local.jobs_root}/${f}")).landing_volume, false) == true
  }
  volumes = merge(
    {
      for name, settings in local.job_volumes :
      name => { schema = "landing", comment = try(settings.description, "") }
    },
    { checkpoints = { schema = "ops", comment = "Auto Loader schema and checkpoint locations" } },
  )
}

resource "databricks_volume" "this" {
  for_each = local.volumes

  catalog_name = local.catalog
  schema_name  = databricks_schema.this[each.value.schema].name
  name         = each.key
  volume_type  = "MANAGED"
  comment      = each.value.comment

  lifecycle {
    precondition {
      condition     = each.value.comment != ""
      error_message = "${each.key} needs a `description:` (jobs/<name>/settings.yml): it becomes the comment of the volume landing.${each.key}."
    }
  }
}
