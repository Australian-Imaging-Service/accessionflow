"""Tests of the deprecated 'attach' command, which accepts its arguments and options but
fails with how to move them onto 'collate folder --secondary-*' (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S5)"""

import os
from pathlib import Path

from click.testing import CliRunner

from accessionflow.cli import attach_cmd

CLEAN_ENV: dict[str, str | None] = {
    key: None for key in os.environ if key.startswith("ACFLOW_")
}


def test_attach_fails_with_the_secondary_options(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "kept.txt").write_text("")
    out = tmp_path / "out"
    result = CliRunner().invoke(
        attach_cmd,
        [
            str(staged),
            str(out),
            "generic/file",
            "/raw/{PatientID}*.ptd",
            r".*/(?P<id>\d+)\.(?P<resource>\w+)\.ptd",
            "--spaces-to-underscores",
        ],
        env=CLEAN_ENV,
    )
    assert result.exit_code == 2, result.output
    for text in (
        "deprecated",
        "collate folder",
        "--secondary-input",
        "--secondary-datatype",
        "--secondary-glob",
        "--secondary-id-pattern",
        "--secondary-spaces-to-underscores",
        "/raw/{PatientID}*.ptd",
    ):
        assert text in result.output
    assert not out.exists()
    assert [p.name for p in staged.iterdir()] == ["kept.txt"]


def test_attach_help_says_it_is_deprecated() -> None:
    result = CliRunner().invoke(attach_cmd, ["--help"], env=CLEAN_ENV)
    assert result.exit_code == 0, result.output
    assert "Deprecated" in result.output
