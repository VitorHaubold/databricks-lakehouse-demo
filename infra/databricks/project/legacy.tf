# The pre-M10 schemas stockout_radar_<layer>, their volumes and grants (DECISIONS #60) leave
# Terraform without being deleted: `destroy = false` only drops them from state. Vitor then drops
# them with `DROP SCHEMA ... CASCADE` (DECISIONS #65, RUNBOOK). Delete this file after that apply.
removed {
  from = databricks_schema.layer
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_volume.m5
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_volume.open_meteo
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_volume.checkpoints
  lifecycle {
    destroy = false
  }
}

removed {
  from = databricks_grants.schema
  lifecycle {
    destroy = false
  }
}
