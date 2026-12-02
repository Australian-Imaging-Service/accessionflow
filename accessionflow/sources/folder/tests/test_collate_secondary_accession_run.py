"""Tests of `collate_secondary_accession_run`, the folder source's secondary run on the
secondary collate steps (see ``prefect-migration-docs/ROADMAP.md``, Phase 1d, S2)"""

import json
import typing as ty
from pathlib import Path

import pytest
from fileformats.generic import File

from accessionflow.api.collate import ListAccessionRuns
from accessionflow.api.collate import secondary as secondary_module
from accessionflow.api.tests.collate.skeletons import (
    ID_PATTERN,
    labels_of,
    write_inbox,
    write_skeleton,
)
from accessionflow.helpers.run_uid import split_staged_name
from accessionflow.model.accession import Accession
from accessionflow.sources.folder.api import collate_secondary_accession_run

TYPED_PATTERN = r".*/(?P<id>\d+)\.(?P<type>\w+)\.(?P<resource>\w+)\.dat"


class Dirs(ty.NamedTuple):
    inbox: Path
    runs: Path
    working: Path
    unprocessed: Path
    errors: Path
    store: Path


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return Dirs(
        tmp_path / "inbox",
        tmp_path / "secondary-runs",
        tmp_path / "proc",
        tmp_path / "unprocessed",
        tmp_path / "errors",
        tmp_path / "store",
    )


def _run(
    dirs: Dirs,
    *relpaths: str,
    identity_pattern: str = ID_PATTERN,
    metadata_store: Path | None | str = "default",
    **kwargs: ty.Any,
) -> list[str]:
    write_inbox(dirs.inbox.parent, *relpaths, inbox_name=dirs.inbox.name)
    return collate_secondary_accession_run(
        [dirs.inbox / r for r in relpaths],
        dirs.runs,
        dirs.working,
        dirs.unprocessed,
        dirs.errors,
        dirs.store if metadata_store == "default" else metadata_store,  # type: ignore[arg-type]
        File,
        "{PatientID}/*.dat",
        identity_pattern,
        source_roots=[dirs.inbox],
        **kwargs,
    )


def _delivered(dirs: Dirs) -> dict[str, Accession]:
    """The delivered runs, by subject"""
    if not dirs.runs.exists():
        return {}
    runs = [
        Accession.load(d)
        for d in sorted(dirs.runs.iterdir())
        if not d.name.startswith("__")
    ]
    return {run.labels["subject"]: run for run in runs}


def _unprocessed(dirs: Dirs) -> dict[str, dict[str, ty.Any]]:
    """The reasons the unprocessed files were left, by their original paths relative to
    the inbox"""
    if not dirs.unprocessed.exists():
        return {}
    (run_dir,) = dirs.unprocessed.iterdir()
    entries = json.loads((run_dir / "unprocessed.json").read_text())
    return {Path(e["original"]).relative_to(dirs.inbox).as_posix(): e for e in entries}


def test_collate_secondary_delivers_a_run_per_skeleton(dirs: Dirs) -> None:
    s1 = write_skeleton(
        dirs.store,
        "s1",
        acquisitions={
            "602": ("PET_SWB", {"SeriesDescription": "PET SWB"}),
            "1": ("Topogram", {}),
        },
        PatientID="P01",
        __combined_from__=["x"],
    )
    write_skeleton(dirs.store, "s2", PatientID="P02")
    errors = _run(
        dirs,
        "P01/602.LISTMODE.dat",
        "P01/602.COUNTRATE.dat",
        "P01/900.SINO.dat",
        "P02/603.LISTMODE.dat",
    )
    assert errors == []
    delivered = _delivered(dirs)
    assert sorted(delivered) == ["s1", "s2"]
    run = delivered["s1"]
    name, run_uid = split_staged_name(next(dirs.runs.glob(f"{s1}_*")).name)
    assert name == s1
    assert run.run_uid == run_uid
    assert run.labels == labels_of("s1")
    assert run.uid == "uid-s1"
    assert "__combined_from__" not in run.metadata
    # Only the acquisitions with files; the skeleton's keeps its type and metadata
    assert sorted(run.acquisitions) == ["602", "900"]
    assert run.acquisitions["602"].type == "PET_SWB"
    assert run.acquisitions["602"].metadata["SeriesDescription"] == "PET SWB"
    assert sorted(run.acquisitions["602"].resources) == ["COUNTRATE", "LISTMODE"]
    assert run.acquisitions["900"].type == "900"
    # The files were delivered: none are left in the input, the working directory or
    # the unprocessed directory
    assert not list(dirs.inbox.rglob("*.dat"))
    assert not list(dirs.working.rglob("*.dat"))
    assert not dirs.unprocessed.exists()
    assert not (dirs.runs / "__build__" / run_uid).exists()


def test_collate_secondary_leaves_unmatched_files(dirs: Dirs) -> None:
    """A file no skeleton selects stays in the input for a later run (Phase 1d, S4); a
    file a skeleton selects but the identity pattern doesn't match is unprocessed"""
    write_skeleton(dirs.store, "s1", PatientID="P01")
    errors = _run(dirs, "P01/602.LISTMODE.dat", "P01/notes.dat", "P99/603.LISTMODE.dat")
    assert errors == []
    assert sorted(_delivered(dirs)) == ["s1"]
    assert (dirs.inbox / "P99" / "603.LISTMODE.dat").exists()
    reasons = _unprocessed(dirs)
    assert sorted(reasons) == ["P01/notes.dat"]
    assert reasons["P01/notes.dat"]["reason"] == "unmatched"
    assert "did not match file path" in reasons["P01/notes.dat"]["detail"]


def test_collate_secondary_claims_waiting_files_once_matched(dirs: Dirs) -> None:
    """A file that waited in the input is collated once its skeleton is stored"""
    assert _run(dirs, "P01/602.LISTMODE.dat") == []
    assert (dirs.inbox / "P01" / "602.LISTMODE.dat").exists()
    write_skeleton(dirs.store, "s1", PatientID="P01")
    assert _run(dirs, "P01/602.LISTMODE.dat") == []
    assert sorted(_delivered(dirs)) == ["s1"]
    assert not (dirs.inbox / "P01" / "602.LISTMODE.dat").exists()


def test_collate_secondary_type_clash_is_an_error(dirs: Dirs) -> None:
    write_skeleton(dirs.store, "s1", acquisitions={"602": ("PET", {})}, PatientID="P01")
    errors = _run(
        dirs,
        "P01/602.CT.LISTMODE.dat",
        "P01/602.PET.COUNTRATE.dat",
        identity_pattern=TYPED_PATTERN,
    )
    (error,) = errors
    assert "602.CT.LISTMODE.dat" in error
    run = _delivered(dirs)["s1"]
    assert list(run.acquisitions["602"].resources) == ["COUNTRATE"]
    reason = _unprocessed(dirs)["P01/602.CT.LISTMODE.dat"]
    assert reason["reason"] == "unmatched"
    assert "'CT'" in reason["detail"]


def test_collate_secondary_resource_clash_leaves_the_skeleton(dirs: Dirs) -> None:
    write_skeleton(dirs.store, "s1", PatientID="P01")
    write_skeleton(dirs.store, "s2", PatientID="P02")
    # Both of s1's files are acquisition 602's LISTMODE resource
    errors = _run(
        dirs,
        "P01/602.LISTMODE.dat",
        "P01/602.LISTMODE_2.dat",
        "P02/603.LISTMODE.dat",
        identity_pattern=r".*/(?P<id>\d+)\.(?P<resource>[A-Z]+)(_\d)?\.dat",
    )
    (error,) = errors
    assert "couldn't be built" in error
    assert sorted(_delivered(dirs)) == ["s2"]
    reasons = _unprocessed(dirs)
    assert sorted(reasons) == ["P01/602.LISTMODE.dat", "P01/602.LISTMODE_2.dat"]
    assert all(r["reason"] == "unmatched" for r in reasons.values())


def test_collate_secondary_delivery_failure(
    dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_skeleton(dirs.store, "s1", PatientID="P01")
    write_skeleton(dirs.store, "s2", PatientID="P02")
    real = secondary_module.move_to_target

    def move_to_target(accession: Accession, *args: ty.Any, **kwargs: ty.Any) -> Path:
        if accession.labels["subject"] == "s1":
            raise OSError("disk full")
        return real(accession, *args, **kwargs)

    monkeypatch.setattr(secondary_module, "move_to_target", move_to_target)
    errors = _run(dirs, "P01/602.LISTMODE.dat", "P02/603.LISTMODE.dat")
    (error,) = errors
    assert "disk full" in error
    assert sorted(_delivered(dirs)) == ["s2"]
    reason = _unprocessed(dirs)["P01/602.LISTMODE.dat"]
    assert reason["reason"] == "failed"
    assert reason["accession"] == "uid-s1"


def test_collate_secondary_raise_errors_moves_the_claim(
    dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_skeleton(dirs.store, "s1", PatientID="P01")

    def move_to_target(*args: ty.Any, **kwargs: ty.Any) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(secondary_module, "move_to_target", move_to_target)
    with pytest.raises(OSError, match="disk full"):
        _run(dirs, "P01/602.LISTMODE.dat", raise_errors=True)
    (moved,) = dirs.errors.iterdir()
    assert list(moved.rglob("602.LISTMODE.dat"))
    assert not dirs.working.exists() or not any(dirs.working.iterdir())


@pytest.mark.parametrize(
    "kwargs, match",
    [
        ({"identity_pattern": r".*/(?P<id>\d+)\.dat"}, "no named group 'resource'"),
        ({"metadata_store": None}, "metadata store is required"),
    ],
)
def test_collate_secondary_bad_configuration_changes_nothing(
    dirs: Dirs, kwargs: dict[str, ty.Any], match: str
) -> None:
    write_skeleton(dirs.store, "s1", PatientID="P01")
    with pytest.raises(ValueError, match=match):
        _run(dirs, "P01/602.LISTMODE.dat", **kwargs)
    assert (dirs.inbox / "P01" / "602.LISTMODE.dat").exists()
    assert not dirs.working.exists()
    assert not dirs.runs.exists()


def test_collate_secondary_without_skeletons(dirs: Dirs) -> None:
    """With nothing to match, nothing is claimed and no run is reserved"""
    assert _run(dirs, "P01/602.LISTMODE.dat") == []
    assert _delivered(dirs) == {}
    assert (dirs.inbox / "P01" / "602.LISTMODE.dat").exists()
    assert not dirs.working.exists()
    assert not dirs.unprocessed.exists()


def test_collate_secondary_runs_group_for_combining(dirs: Dirs) -> None:
    """Two runs of the same session are grouped by the combine steps, as S3 combines
    them"""
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    assert _run(dirs, "P01/602.LISTMODE.dat") == []
    assert _run(dirs, "P01/603.LISTMODE.dat") == []
    (group,) = ListAccessionRuns(dirs.runs).act()
    assert group.name == s1
    assert len(group.run_dirs) == 2
