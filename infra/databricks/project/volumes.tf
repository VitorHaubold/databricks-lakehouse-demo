# Managed volumes: Free Edition has no external locations to point at.
locals {
  # One landing volume per source folder, commented with the source job's description.
  volumes = merge(
    {
      for name, job in local.source_jobs :
      name => { schema = "landing", comment = try(job.description, "") }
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
      error_message = "sources/${each.key}/job.yml needs a `description:` on its job: it becomes the comment of the volume landing.${each.key}."
    }
  }
}
