terraform {
  required_version = ">= 1.10"

  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.0"
    }
  }
}

# The provider reads DATABRICKS_CONFIG_PROFILE (an admin's login on the laptop that applies).
provider "databricks" {}
