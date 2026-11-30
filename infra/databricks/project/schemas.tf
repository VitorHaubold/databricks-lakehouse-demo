locals {
  repo_root = "${path.module}/../../.."

  # A source or datamart is a folder with a job.yml, so its volume or schema comes from that folder
  # and the job's `description` (the plan fails on a job without one). Folders starting with "_" are
  # drafts. A job file defines exactly one job under resources.jobs.
  mart_jobs = {
    for f in fileset(local.repo_root, "datamarts/*/job.yml") :
    basename(dirname(f)) => values(yamldecode(file("${local.repo_root}/${f}")).resources.jobs)[0]
    if !startswith(basename(dirname(f)), "_")
  }
  source_jobs = {
    for f in fileset(local.repo_root, "sources/*/job.yml") :
    basename(dirname(f)) => values(yamldecode(file("${local.repo_root}/${f}")).resources.jobs)[0]
    if !startswith(basename(dirname(f)), "_")
  }

  # Kimball bus on a medallion lakehouse (DECISIONS #60): shared integration layers per source
  # system, one schema of conformed dimensions, and one gold schema per datamart.
  base_schemas = {
    landing   = { layer = "landing", comment = "Raw files as received, one volume per source system" }
    bronze    = { layer = "bronze", comment = "Append-only copies of the landed files" }
    silver    = { layer = "silver", comment = "Cleaned, typed, one row per business key" }
    conformed = { layer = "gold", comment = "Conformed dimensions shared by every datamart" }
    gold      = { layer = "gold", comment = "Gold tables of every job: facts and aggregates for consumers" }
    ops       = { layer = "ops", comment = "Pipeline bookkeeping: watermarks, quarantine, quality results, reconciliation, runs" }
  }
  mart_schemas = {
    for name, job in local.mart_jobs : name => { layer = "gold", comment = try(job.description, "") }
  }
  schemas = merge(local.base_schemas, local.mart_schemas)
}

resource "databricks_schema" "this" {
  for_each = local.schemas

  catalog_name = local.catalog
  name         = each.key
  comment      = each.value.comment
  properties = {
    layer = each.value.layer
  }

  lifecycle {
    precondition {
      condition     = each.value.comment != ""
      error_message = "datamarts/${each.key}/job.yml needs a `description:` on its job: it becomes the comment of the schema ${each.key}."
    }
  }
}
