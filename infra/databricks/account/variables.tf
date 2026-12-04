variable "account_id" {
  description = "Databricks account ID."
  type        = string
}

variable "region" {
  description = "Cloud region of the metastore."
  type        = string
  default     = "us-east-1"
}

variable "workspace_ids" {
  description = "Workspace ID per environment, for example { dev = ..., staging = ..., prod = ... }."
  type        = map(number)
}

variable "workspace_urls" {
  description = "Workspace URL per environment. Only the prod workspace is used here."
  type        = map(string)
}

variable "domain" {
  type        = string
  description = "Data domain in snake_case; the catalogs are <env>_<domain>."
}

variable "project" {
  type        = string
  description = "Project name in snake_case; the cluster policy and its tag use it with dashes."
}
