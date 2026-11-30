# Managed volumes: Free Edition has no external locations to point at.
locals {
  # One landing volume per source folder (the source job's description) and, outside dev, per jobs/
  # folder with `landing_volume: true` in its settings.yml (its description). In dev the engineer
  # creates a job's volume by hand (dev is theirs to shape), so Terraform never collides with it.
  job_volumes = {
    for f in fileset(local.repo_root, "jobs/*/settings.yml") :
    basename(dirname(f)) => yamldecode(file("${local.repo_root}/${f}"))
    if !local.is_dev && !startswith(basename(dirname(f)), "_") && try(yamldecode(file("${local.repo_root}/${f}")).landing_volume, false) == true
  }
  volumes = merge(
    {
      for name, job in local.source_jobs :
      name => { schema = "landing", comment = try(job.description, "") }
    },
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
      error_message = "${each.key} needs a `description:` (sources/<name>/job.yml job, or jobs/<name>/settings.yml): it becomes the comment of the volume landing.${each.key}."
    }
  }
}
