from dataclasses import dataclass

# `settings` covers the whole job folder: its name, its step file names and `settings.yml`.
TOPICS = ("notebook_step", "sql_step", "settings", "quality", "incremental_silver", "ownership")

STEP_NAME = "NN_<what>.ipynb or NN_<what>.sql (two digits, lower case, e.g. 01_load.ipynb)"
ALLOWED_KEYS = ("description", "landing_volume", "run_after", "schedule")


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
        "A step never names an environment's catalog (dev_supply_chain, staging_supply_chain, "
        "prod_supply_chain). The catalog comes from the job, so one step runs in every "
        "environment.",
        'Read it from the widget: dbutils.widgets.text("catalog", "dev_supply_chain") and '
        'catalog = dbutils.widgets.get("catalog"). In SQL use IDENTIFIER(:catalog || '
        "'.schema.table').",
    ),
    Rule(
        "table.create_catalog",
        "sql_step",
        "Every table a step creates is written so the platform can read its columns. In a "
        'notebook the name is f"{catalog}.<schema>.<table>" (in a variable or inline) with the '
        "full column list. In a SQL step the file starts with USE IDENTIFIER(:catalog || "
        "'.<schema>') and the CREATE TABLE IF NOT EXISTS lists every column.",
        'Set the table name from the catalog, for example silver = f"{catalog}.silver.x", and '
        "write CREATE TABLE IF NOT EXISTS with every column and a comment.",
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
        "run_after is a list of schema.table names, without the catalog.",
        "Write it as a list, for example run_after: [silver.sales_daily].",
    ),
    Rule(
        "settings.landing_volume",
        "settings",
        "landing_volume is true or false.",
        "Write landing_volume: true or landing_volume: false.",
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
