"""A jobs repo pins the platform in platform.yml; its jobs then install that release's wheel."""

import pytest

from lakehouse.generate import write_all

SETTINGS = "description: A test job\nkind: source\n"
IDS = "domain: acme\nproject: demo_project\n"


def make_job(root):
    folder = root / "jobs" / "x"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(SETTINGS)
    (folder / "01_load.sql").write_text("SELECT 1;\n")


def test_a_pinned_platform_installs_the_release_wheel(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text(IDS + "version: 2.0.1\n")

    written = write_all(tmp_path, tmp_path)

    url = "releases/download/platform-v2.0.1/lakehouse_platform-2.0.1-py3-none-any.whl"
    texts = [path.read_text() for path in written if path.name.endswith(".job.yml")]
    assert len(texts) == 3
    assert all(url in text and "dist/*.whl" not in text for text in texts)


def test_without_a_pin_the_jobs_install_the_local_build(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text(IDS)

    write_all(tmp_path, tmp_path)

    assert "- ../../dist/*.whl" in (tmp_path / "resources" / "jobs" / "x.job.yml").read_text()


def test_a_bad_pin_is_named(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text(IDS + "version: latest\n")

    with pytest.raises(ValueError, match=r"platform\.yml"):
        write_all(tmp_path, tmp_path)


@pytest.mark.parametrize("missing", ["domain", "project"])
def test_a_missing_domain_or_project_is_named(tmp_path, missing):
    make_job(tmp_path)
    keys = {"domain": "acme", "project": "demo_project"}
    del keys[missing]
    (tmp_path / "platform.yml").write_text("".join(f"{k}: {v}\n" for k, v in keys.items()))

    with pytest.raises(ValueError, match=missing):
        write_all(tmp_path, tmp_path)


def test_the_jobs_are_named_after_the_project(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text(IDS)

    written = write_all(tmp_path, tmp_path)

    names = sorted(path.name for path in written if path.name.endswith(".job.yml"))
    assert names == ["demo_project_context.job.yml", "demo_project_pipeline.job.yml", "x.job.yml"]
