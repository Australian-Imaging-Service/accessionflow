"""The stages whose subcommands are provided by store plugins"""

import os
from pathlib import Path
from unittest.mock import MagicMock

import click
import pytest
from click.testing import CliRunner

from accessionflow.cli import cli, label_command, label_group
from accessionflow.cli.label_options import (
    LabelOptions,
    neutral_label_options,
    neutral_labels,
)
from accessionflow.model.store import Store, get_store, store_plugins

CLEAN_ENV = {key: None for key in os.environ if key.startswith("ACFLOW_")}


def test_xnat_plugin_is_found() -> None:
    assert "xnat" in store_plugins()
    xnat = get_store("xnat")
    assert (xnat.name, xnat.title, xnat.multiple_resources) == ("xnat", "XNAT", True)


def test_get_store_names_the_installed_plugins() -> None:
    with pytest.raises(ValueError, match="installed: .*xnat"):
        get_store("not-a-store")


def test_stages_list_the_plugin_subcommands() -> None:
    runner = CliRunner()
    for stage in ("label", "store", "check-store"):
        result = runner.invoke(cli, [stage, "--help"], env=CLEAN_ENV)
        assert result.exit_code == 0, result.output
        assert "xnat" in result.output


def test_missing_store_plugin_is_explained() -> None:
    result = CliRunner().invoke(cli, ["store", "nope", "x"], env=CLEAN_ENV)
    assert result.exit_code == 2
    assert "no store plugin named 'nope' is installed" in result.output
    assert "accessionflow.stores.nope" in result.output
    assert "xnat" in result.output  # the stores that are available


def test_label_xnat_maps_scan_to_acquisition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import accessionflow.cli.label_cli as label_cli

    label = MagicMock(return_value=[])
    monkeypatch.setattr(label_cli, "label", label)
    (tmp_path / "in").mkdir()
    result = CliRunner().invoke(
        cli,
        [
            "label",
            "xnat",
            str(tmp_path / "in"),
            str(tmp_path / "out"),
            "--subject",
            "{PatientID}_{StudyDate:%Y%m%d}",
            "--scan",
            "ProtocolName",
            "--constant-project-id",
            "PROJ",
        ],
        env=CLEAN_ENV,
    )
    assert result.exit_code == 0, result.output
    kwargs = label.call_args.kwargs
    assert kwargs["label_fields"] == {
        "project": "StudyComments",
        "subject": "{PatientID}_{StudyDate:%Y%m%d}",
        "session": "AccessionNumber",
    }
    assert list(kwargs["label_fields"]) == ["project", "subject", "session"]
    assert kwargs["acquisition_field"] == "ProtocolName"
    assert kwargs["constant_labels"] == {"project": "PROJ"}
    assert "store_type" not in kwargs
    assert kwargs["single_resource"] is False  # XNAT scans hold several resources
    assert kwargs["store_levels"] is False


def test_label_single_resource_follows_store_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import accessionflow.cli.label_cli as label_cli

    label = MagicMock(return_value=[])
    monkeypatch.setattr(label_cli, "label", label)
    data_store = Store(name="singleres", title="Single", multiple_resources=False)
    label_command(
        data_store, label_options=neutral_label_options, resolve_labels=neutral_labels
    )
    try:
        (tmp_path / "in").mkdir()
        result = CliRunner().invoke(
            cli,
            ["label", "singleres", str(tmp_path / "in"), str(tmp_path / "out")],
            env=CLEAN_ENV,
        )
        assert result.exit_code == 0, result.output
        assert label.call_args.kwargs["single_resource"] is True
    finally:
        del label_group.commands["singleres"]


def test_label_xnat_options_keep_their_env_vars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import accessionflow.cli.label_cli as label_cli

    label = MagicMock(return_value=[])
    monkeypatch.setattr(label_cli, "label", label)
    (tmp_path / "in").mkdir()
    env = dict(
        CLEAN_ENV,
        ACFLOW_PROJECT="StudyID",
        ACFLOW_SESSION="StudyInstanceUID",
        ACFLOW_SCAN="SeriesNumber",
        ACFLOW_CONSTANT_PROJECT_ID="PROJ",
    )
    result = CliRunner().invoke(
        cli, ["label", "xnat", str(tmp_path / "in"), str(tmp_path / "out")], env=env
    )
    assert result.exit_code == 0, result.output
    kwargs = label.call_args.kwargs
    assert kwargs["label_fields"]["project"] == "StudyID"
    assert kwargs["label_fields"]["session"] == "StudyInstanceUID"
    assert kwargs["acquisition_field"] == "SeriesNumber"
    assert kwargs["constant_labels"] == {"project": "PROJ"}


def _dataset_options(command):  # type: ignore[no-untyped-def]
    """A store plugin's own label options: one, for the project"""
    return click.option("--dataset", "dataset", default="StudyID", envvar="TEST_DS")(
        command
    )


def _dataset_labels(dataset: str) -> LabelOptions:
    return LabelOptions(
        label_fields={"project": dataset, "subject": "PatientID", "session": "Visit"},
        acquisition_field=None,
        constant_labels={},
    )


def test_label_command_takes_the_store_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A store plugin gives its own label options and turns them into the labels"""
    import accessionflow.cli.label_cli as label_cli

    label = MagicMock(return_value=[])
    monkeypatch.setattr(label_cli, "label", label)
    command = label_command(
        Store(name="testrepo", title="Test"),
        label_options=_dataset_options,
        resolve_labels=_dataset_labels,
    )
    try:
        assert label_group.commands["testrepo"] is command
        # After the arguments, before the options that all stores share
        names = [param.name for param in command.params]
        assert names[:3] == ["input_dir", "output_dir", "dataset"]
        assert "include_types" in names[3:]
        (tmp_path / "in").mkdir()
        args = ["label", "testrepo", str(tmp_path / "in"), str(tmp_path / "out")]
        result = CliRunner().invoke(cli, args, env=dict(CLEAN_ENV, TEST_DS="Study"))
        assert result.exit_code == 0, result.output
        kwargs = label.call_args.kwargs
        assert kwargs["label_fields"] == {
            "project": "Study",
            "subject": "PatientID",
            "session": "Visit",
        }
        assert kwargs["acquisition_field"] is None
        assert kwargs["single_resource"] is False
        assert kwargs["store_levels"] is False
    finally:
        del label_group.commands["testrepo"]


@pytest.mark.parametrize("old", ["upload", "check-upload", "fields", "collate-orthanc"])
def test_former_command_names_are_gone(old: str) -> None:
    """The names the stages had before they were renamed aren't kept as aliases"""
    result = CliRunner().invoke(cli, [old, "--help"], env=CLEAN_ENV)
    assert result.exit_code != 0
    assert f"No such command '{old}'" in result.output


@pytest.fixture
def folder_label(monkeypatch: pytest.MonkeyPatch):
    """'label folder', whose levels are named when labelling, with 'label' mocked"""
    import accessionflow.cli.label_cli as label_cli

    label = MagicMock(return_value=[])
    monkeypatch.setattr(label_cli, "label", label)
    return label


def test_label_levels_named_by_user(
    tmp_path: Path, folder_label, monkeypatch: pytest.MonkeyPatch
) -> None:
    import accessionflow.cli.label_cli as label_cli

    logger = MagicMock()
    monkeypatch.setattr(label_cli, "logger", logger)
    (tmp_path / "in").mkdir()
    args = ["label", "folder", str(tmp_path / "in"), str(tmp_path / "out")]
    result = CliRunner().invoke(
        cli,
        args
        + [
            "--level",
            "site",
            "SiteID",
            "--level",
            "subject",
            "PatientID",
            "--level",
            "visit",
            "{StudyDate:%Y%m%d}",
            "--constant-label",
            "site",
            "SYD",
        ],
        env=CLEAN_ENV,
    )
    assert result.exit_code == 0, result.output
    kwargs = folder_label.call_args.kwargs
    assert list(kwargs["label_fields"].items()) == [
        ("site", "SiteID"),
        ("subject", "PatientID"),
        ("visit", "{StudyDate:%Y%m%d}"),
    ]
    assert kwargs["constant_labels"] == {"site": "SYD"}
    assert kwargs["acquisition_field"] == "SeriesDescription"
    assert "store_type" not in kwargs
    # The levels are kept for the store, and the accession labelled project, subject
    # and session from them, which is deprecated
    assert kwargs["store_levels"] is True
    (warning,) = logger.warning.call_args_list
    assert "'label folder --level'" in warning.args[0]
    assert "deprecated" in warning.args[0]


def test_label_levels_from_env(tmp_path: Path, folder_label) -> None:
    (tmp_path / "in").mkdir()
    result = CliRunner().invoke(
        cli,
        ["label", "folder", str(tmp_path / "in"), str(tmp_path / "out")],
        env=dict(CLEAN_ENV, ACFLOW_LEVELS="site SiteID subject PatientID"),
    )
    assert result.exit_code == 0, result.output
    assert folder_label.call_args.kwargs["label_fields"] == {
        "site": "SiteID",
        "subject": "PatientID",
    }


@pytest.mark.parametrize(
    "extra,message",
    [
        ([], "--level"),
        (["--level", "site", "A", "--level", "site", "B"], "repeated"),
        (["--level", "acquisition", "A"], "repeated"),
        (["--level", "site", "A", "--constant-label", "visit", "X"], "visit"),
        (["--level", "not a name", "A"], "valid identifiers"),
    ],
)
def test_label_levels_named_by_user_are_checked(
    tmp_path: Path, folder_label, extra: list[str], message: str
) -> None:
    (tmp_path / "in").mkdir()
    result = CliRunner().invoke(
        cli,
        ["label", "folder", str(tmp_path / "in"), str(tmp_path / "out")] + extra,
        env=CLEAN_ENV,
    )
    assert result.exit_code != 0
    assert message in result.output or message in str(result.exception)
    folder_label.assert_not_called()
