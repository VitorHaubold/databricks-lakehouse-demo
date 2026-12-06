# infra/databricks/shared

What every domain shares, in one state (`databricks/shared.tfstate`). A platform admin applies it with `make tf-shared JOBS_ROOTS=<root>,<root>`; `make tf-plan-shared` plans it and runs the plan guard.

- The twelve layer catalogs `<env>_<layer>` (`dev`, `staging`, `prod` × `bronze`, `silver`, `gold`, `ops`). Free Edition creates catalogs only by SQL, so `make catalogs` creates them first and `import` blocks adopt them. No grants here: the domain stacks grant their robots, and people get grants in the UI.
- The starter warehouse (imported) and its authoritative access list, built from every jobs root's `platform.yml`: per domain the robots `sp_<project>_staging` and `_prod` and, if `app` is declared, `sp_<project>_app`, each `CAN_USE`; the `warehouse_groups` as `<domain>_<key>` at their level; and `TF_VAR_extra_warehouse_principals`, each `CAN_USE`. Workspace admins keep `CAN_MANAGE`.

The principals are looked up by name, so the plan only works after every domain stack is applied, and the groups in `warehouse_groups` must exist (made in the UI) before the apply.
