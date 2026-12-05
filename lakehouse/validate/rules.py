from dataclasses import dataclass

from lakehouse.config import KINDS, kind_parameters

# `settings` covers the whole job folder: its name, its step file names and `settings.yml`.
TOPICS = ("notebook_step", "sql_step", "settings", "quality", "incremental_silver", "ownership")

STEP_NAME = "NN_<what>.ipynb or NN_<what>.sql (two digits, lower case, e.g. 01_load.ipynb)"
ALLOWED_KEYS = ("description", "kind", "run_after", "schedule")
RUN_AFTER_LAYERS = ("silver", "conformed", "ops")
KIND_PARAMETERS = "; ".join(f"{kind} gets {', '.join(kind_parameters(kind))}" for kind in KINDS)


@dataclass(frozen=True)
class Rule:
    id: str
    topic: str
    text: str
    fix: str


@dataclass(frozen=True)
class Violation:
    rule_id: str
    path: str
    line: int | None
    message: str
    fix: str


RULES: tuple[Rule, ...] = (
    Rule(
        "notebook.linear",
        "notebook_step",
        "A job notebook is a plain script that reads top to bottom. It has no class, no "
        "decorator and no helper function. The only functions allowed are the two that Spark "
        "calls for you: merge_batch (foreachBatch) and simulate_series (applyInPandas).",
        "Write the code inline in the cell. If two cells need the same code, write it twice. "
        "Use a loop when the same step runs for a list.",
    ),
    Rule(
        "notebook.parse",
        "notebook_step",
        "A step notebook must be a Jupyter file whose code cells are valid Python.",
        "Open the notebook, fix the cell named in the message, and save it as Jupyter (.ipynb).",
    ),
    Rule(
        "step.ipynb",
        "notebook_step",
        "Notebooks are saved as Jupyter (.ipynb). Source-format notebooks (.py) are not supported.",
        "Create a new notebook in your Git folder, paste the cells into it and save it as "
        f"Jupyter (.ipynb). A step is named {STEP_NAME}.",
    ),
    Rule(
        "catalog.hard_coded",
        "notebook_step",
        "A step never names a catalog (`<env>_<layer>`, such as the silver catalog of dev), "
        "not even in a widget default, and never builds one from env and a layer suffix. The "
        "namespaces come from the job's parameters, so one step runs in every environment.",
        'Read the namespace from its parameter: silver = dbutils.widgets.get("silver") and '
        "f\"{silver}.items\" in a notebook, IDENTIFIER(:silver || '.items') in SQL.",
    ),
    Rule(
        "table.kind_param",
        "notebook_step",
        f"A step reads only the parameters its job's kind gets: {KIND_PARAMETERS}. There is no "
        "catalog parameter.",
        "Use a parameter of the job's kind, or change kind in settings.yml. To read another "
        "job's bronze or gold, read what it publishes in silver or conformed instead.",
    ),
    Rule(
        "table.param",
        "sql_step",
        "Every table a step reads or writes is named through a namespace parameter: "
        "f\"{silver}.items\" in a notebook, IDENTIFIER(:silver || '.items') in SQL, or a bare "
        "name after USE IDENTIFIER(:silver). A bare layer.table such as silver.stores, or a bare "
        "name with no such USE (a temporary view or CTE of the step aside), is refused: under "
        "layer catalogs it resolves in the wrong catalog. Every CREATE TABLE IF NOT EXISTS "
        "lists its columns so the platform can read them.",
        'Write the name from the parameter, for example items = f"{silver}.items", or '
        "IDENTIFIER(:silver || '.items') in SQL, and list every column with a comment.",
    ),
    Rule(
        "step.name",
        "settings",
        "A step file is named NN_<what>.ipynb or NN_<what>.sql. Only settings.yml, README.md "
        "and contract.json may sit next to the steps.",
        f"Rename it to {STEP_NAME}.",
    ),
    Rule(
        "step.number",
        "settings",
        "Each step number is used once in a job, because the steps run in number order.",
        f"Give the steps different numbers. A step is named {STEP_NAME}.",
    ),
    Rule(
        "step.task",
        "settings",
        "Two steps of one job may not have the same name after the number, because each step "
        "becomes a task named after it.",
        "Give one of the two steps another name after the number.",
    ),
    Rule(
        "step.none",
        "settings",
        "A job folder holds at least one step.",
        f"Add a step named {STEP_NAME}.",
    ),
    Rule(
        "job.name",
        "settings",
        "A job folder name is a lower-case identifier: letters, digits and underscores, "
        "starting with a letter.",
        "Rename the folder, for example fuel_prices.",
    ),
    Rule(
        "settings.missing",
        "settings",
        "Every job folder has a settings.yml with a description.",
        "Create jobs/<name>/settings.yml with a line: description: <what the job does>.",
    ),
    Rule(
        "settings.format",
        "settings",
        "settings.yml is valid YAML and a mapping of keys to values.",
        "Write it as key: value lines, for example description: EIA weekly fuel prices.",
    ),
    Rule(
        "settings.keys",
        "settings",
        f"settings.yml uses only these keys: {', '.join(ALLOWED_KEYS)}.",
        f"Remove the other keys. Allowed: {', '.join(ALLOWED_KEYS)}.",
    ),
    Rule(
        "settings.kind",
        "settings",
        f"settings.yml has a kind, one of {', '.join(KINDS)}. It sets the namespaces the job "
        f"gets: {KIND_PARAMETERS}.",
        "Add a line kind: source (loads one source into its bronze and silver), conformed "
        "(builds the shared conformed tables) or mart (builds one gold schema).",
    ),
    Rule(
        "settings.description",
        "settings",
        "settings.yml has a description, written as text.",
        "Add a line: description: <what the job does>.",
    ),
    Rule(
        "settings.trigger",
        "settings",
        "A job has a schedule or a run_after list, not both.",
        "Keep one of them. A job with neither runs only when you start it.",
    ),
    Rule(
        "settings.schedule",
        "settings",
        "schedule is a Quartz cron string, in UTC.",
        'Write it in quotes, for example schedule: "0 0 6 ? * MON".',
    ),
    Rule(
        "settings.run_after",
        "settings",
        f"run_after is a list of <layer>.<table> ids, where layer is one of "
        f"{', '.join(RUN_AFTER_LAYERS)}.",
        "Write it as a list, for example run_after: [silver.sales_daily, conformed.dim_store].",
    ),
    Rule(
        "ownership.one_owner",
        "ownership",
        "Exactly one job creates each table. Other jobs may write to it or read it, never "
        "create it again.",
        "Remove the CREATE from one job. Let that job read the table the owner builds, and "
        "list it in run_after.",
    ),
)

_BY_ID = {rule.id: rule for rule in RULES}


def rules(topic: str | None = None) -> list[Rule]:
    """The rules of one topic, or all of them."""
    return [rule for rule in RULES if topic is None or rule.topic == topic]


def found(rule_id: str, path: str, message: str, line: int | None = None) -> Violation:
    """A violation of a registered rule; the fix comes from the rule, so it is written once."""
    return Violation(rule_id, path, line, message, _BY_ID[rule_id].fix)
