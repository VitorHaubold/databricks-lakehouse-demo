import json

import pytest

from lakehouse.validate import RULES, TOPICS, main, read_job_files, rules, step_names
from lakehouse.validate import validate as validate_in

DOMAIN = "acme"
SETTINGS = "description: A test job\n"
CREATE = 'spark.sql(f"CREATE TABLE IF NOT EXISTS {t} (a INT)")'


def notebook(*cells):
    return json.dumps({"cells": [{"cell_type": "code", "source": [cell]} for cell in cells]})


def table_notebook(table):
    return notebook(f't = f"{{catalog}}.{table}"\n{CREATE}')


def job(name="x", settings=SETTINGS, **steps):
    """The files of one job folder, keyed by repo path; `steps` maps file name to text."""
    files = {f"jobs/{name}/{file}": text for file, text in steps.items()}
    if settings is not None:
        files[f"jobs/{name}/settings.yml"] = settings
    return files


def validate(files):
    return validate_in(files, DOMAIN)


def ids(files):
    return [violation.rule_id for violation in validate(files)]


def test_a_correct_job_has_no_violations():
    files = job(**{"01_a.ipynb": table_notebook("silver.a"), "02_b.sql": "SELECT 1"})
    assert validate(files) == []


def test_linear_notebook_passes():
    assert ids(job(**{"01_a.ipynb": notebook("x = 1", "for i in range(2):\n    x += i")})) == []


def test_helper_function_is_reported_with_cell_and_line():
    files = job(**{"01_a.ipynb": notebook("x = 1", "y = 2\ndef clean():\n    return 1")})
    [violation] = validate(files)
    assert violation.rule_id == "notebook.linear"
    assert violation.path == "jobs/x/01_a.ipynb"
    assert "cell 2" in violation.message
    assert violation.line == 2
    assert violation.fix


def test_class_and_decorator_are_reported():
    files = job(**{"01_a.ipynb": notebook("class A:\n    pass", "@cache\ndef merge_batch(): ...")})
    assert ids(files) == ["notebook.linear", "notebook.linear"]


def test_merge_batch_and_simulate_series_are_allowed():
    cell = (
        "def merge_batch(batch, batch_id):\n    pass\n\ndef simulate_series(pdf):\n    return pdf"
    )
    assert ids(job(**{"01_a.ipynb": notebook(cell)})) == []


def test_magic_and_empty_cells_do_not_break_parsing():
    cells = ("%pip install x", "%sql SELECT 1", "", "%sql\nSELECT a\nFROM t", "!ls\nx = 1")
    assert validate(job(**{"01_a.ipynb": notebook(*cells)})) == []


def test_a_notebook_that_cannot_be_parsed_is_reported_not_raised():
    files = job(**{"01_a.ipynb": "not json", "02_b.ipynb": notebook("x = (")})
    assert ids(files) == ["notebook.parse", "notebook.parse"]


def test_step_name_must_be_numbered():
    assert ids(job(**{"bronze.sql": "SELECT 1", "01_a.sql": "SELECT 1"})) == ["step.name"]


def test_source_format_notebook_is_rejected():
    [violation] = validate(job(**{"01_a.py": "x = 1"}))
    assert violation.rule_id == "step.ipynb"
    assert "Jupyter" in violation.fix


def test_step_numbers_and_task_names_must_be_unique_and_a_job_needs_steps():
    assert ids(job(**{"01_a.sql": "SELECT 1", "01_b.sql": "SELECT 1"})) == ["step.number"]
    assert ids(job(**{"01_a.sql": "SELECT 1", "02_a.ipynb": notebook("x = 1")})) == ["step.task"]
    assert ids(job()) == ["step.none"]


def test_job_folder_name_is_a_lower_case_identifier():
    assert ids(job(name="Bad-Name", **{"01_a.sql": "SELECT 1"})) == ["job.name"]


def test_readme_contract_dotfiles_and_underscore_folders_are_not_steps():
    files = job(**{"01_a.sql": "SELECT 1", "README.md": "hi", "contract.json": "{}", ".x": ""})
    files["jobs/_generate/anything.txt"] = "x"
    files["jobs/x/scratch/notes.txt"] = "x"
    assert validate(files) == []


def test_unknown_settings_key():
    [violation] = validate(job(settings=SETTINGS + "owner: me\n", **{"01_a.sql": "SELECT 1"}))
    assert violation.rule_id == "settings.keys"
    for key in ("description", "schedule", "run_after", "landing_volume"):
        assert key in violation.fix


@pytest.mark.parametrize(
    ("settings", "rule_id"),
    [
        (None, "settings.missing"),
        ("a: [", "settings.format"),
        ("- a\n", "settings.format"),
        ("schedule: '0 0 5 * * ?'\n", "settings.description"),
        (SETTINGS + "schedule: '0 0 5 * * ?'\nrun_after: [silver.a]\n", "settings.trigger"),
        (SETTINGS + "schedule: 5\n", "settings.schedule"),
        (SETTINGS + "run_after: [silver]\n", "settings.run_after"),
        (SETTINGS + "landing_volume: maybe\n", "settings.landing_volume"),
    ],
)
def test_settings_errors(settings, rule_id):
    files = job(settings=settings, **{"01_a.sql": "SELECT 1"})
    assert ids(files) == [rule_id]
    assert all(v.path.startswith("jobs/x") for v in validate(files))


def test_hard_coded_catalog():
    cell = notebook('spark.table("dev_acme.silver.x")')
    [violation] = validate(job(**{"01_a.ipynb": cell}))
    assert violation.rule_id == "catalog.hard_coded"
    assert "cell 1" in violation.message
    assert ids(job(**{"01_a.sql": "SELECT * FROM prod_acme.silver.x"})) == ["catalog.hard_coded"]


def test_the_catalog_widget_default_is_allowed():
    cell = notebook('dbutils.widgets.text("catalog", "dev_acme")')
    assert ids(job(**{"01_a.ipynb": cell})) == []


def test_create_without_catalog_variable():
    cell = notebook('spark.sql("CREATE TABLE IF NOT EXISTS silver.x (a INT)")')
    [violation] = validate(job(**{"01_a.ipynb": cell}))
    assert violation.rule_id == "table.create_catalog"
    assert violation.path == "jobs/x/01_a.ipynb"
    assert ids(job(**{"01_a.sql": "CREATE TABLE IF NOT EXISTS x (a INT)"})) == [
        "table.create_catalog"
    ]


def test_two_jobs_create_the_same_table():
    files = {
        **job("a", **{"01_a.ipynb": table_notebook("silver.t")}),
        **job("b", **{"01_b.ipynb": table_notebook("silver.t")}),
    }
    [violation] = validate(files)
    assert violation.rule_id == "ownership.one_owner"
    assert "jobs/a" in violation.message
    assert "jobs/b" in violation.message
    assert "silver.t" in violation.message


def test_rules_by_topic():
    assert rules() == list(RULES)
    assert {rule.topic for rule in rules("settings")} <= {"settings"}
    assert "settings.keys" in [rule.id for rule in rules("settings")]
    assert all(rule.topic in TOPICS and rule.text and rule.fix for rule in RULES)
    assert len({rule.id for rule in RULES}) == len(RULES)


def test_every_violation_uses_a_registered_rule():
    bad = {
        **job(settings=SETTINGS + "x: 1\n", **{"01_a.ipynb": notebook("def f(): ...")}),
        **job("Bad", **{"x.sql": ""}),
    }
    assert {v.rule_id for v in validate(bad)} <= {rule.id for rule in RULES}


def test_read_job_files_reads_step_level_files_only(tmp_path):
    folder = tmp_path / "jobs" / "x"
    (folder / "scratch").mkdir(parents=True)
    (folder / "01_a.sql").write_text("SELECT 1")
    (folder / "settings.yml").write_text(SETTINGS)
    (folder / ".hidden").write_text("")
    (folder / "scratch" / "n.py").write_text("")
    (tmp_path / "jobs" / "_generate").mkdir()
    (tmp_path / "jobs" / "_generate" / "a.sql").write_text("")
    (tmp_path / "jobs" / "top.ipynb").write_text("")
    assert read_job_files(tmp_path / "jobs") == {
        "jobs/x/01_a.sql": "SELECT 1",
        "jobs/x/settings.yml": SETTINGS,
    }


def test_step_names_are_the_steps_in_number_order():
    names = ["settings.yml", "02_b.sql", "README.md", "01_a.ipynb", "notes.txt"]
    assert step_names(names) == ("01_a.ipynb", "02_b.sql")


def test_main_prints_each_violation_and_exits_one(tmp_path, capsys):
    folder = tmp_path / "jobs" / "x"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(SETTINGS + "owner: me\n")
    (folder / "01_a.sql").write_text("SELECT 1")
    assert main(["--domain", DOMAIN, str(tmp_path / "jobs")]) == 1
    out = capsys.readouterr().out
    assert "jobs/x/settings.yml" in out
    assert "[settings.keys]" in out
    (folder / "settings.yml").write_text(SETTINGS)
    assert main(["--domain", DOMAIN, str(tmp_path / "jobs")]) == 0


def test_main_without_a_domain_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("LAKEHOUSE_DOMAIN", raising=False)
    with pytest.raises(SystemExit) as exit_info:
        main([str(tmp_path)])
    assert exit_info.value.code == 2
    assert "domain" in capsys.readouterr().err
