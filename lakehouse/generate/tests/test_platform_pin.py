"""A jobs repo pins the platform in platform.yml; its jobs then install that release's wheel."""

import pytest

from lakehouse.generate import write_all

SETTINGS = "description: A test job\n"


def make_job(root):
    folder = root / "jobs" / "x"
    folder.mkdir(parents=True)
    (folder / "settings.yml").write_text(SETTINGS)
    (folder / "01_load.sql").write_text("SELECT 1;\n")


def test_a_pinned_platform_installs_the_release_wheel(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text("version: 2.0.1\n")

    written = write_all(tmp_path, tmp_path)

    url = "releases/download/platform-v2.0.1/stockout_radar-2.0.1-py3-none-any.whl"
    texts = [path.read_text() for path in written]
    assert len(texts) == 3
    assert all(url in text and "dist/*.whl" not in text for text in texts)


def test_without_a_pin_the_jobs_install_the_local_build(tmp_path):
    make_job(tmp_path)

    write_all(tmp_path, tmp_path)

    assert "- ../../dist/*.whl" in (tmp_path / "resources" / "jobs" / "x.job.yml").read_text()


def test_a_bad_pin_is_named(tmp_path):
    make_job(tmp_path)
    (tmp_path / "platform.yml").write_text("version: latest\n")

    with pytest.raises(ValueError, match=r"platform\.yml"):
        write_all(tmp_path, tmp_path)
