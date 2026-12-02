"""Tests of the secondary combine API entry, `combine_secondary_accession_runs` (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S3). The step that removes the copy in
the metadata store, `RemoveMetadataSkeleton`, is tested in
``api/tests/collate/test_combine.py``"""

import json
import typing as ty
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fileformats.generic import File

from accessionflow.api import combine_secondary_accession_runs
from accessionflow.api.collate import ERROR_MANIFEST, ListAccessionRuns
from accessionflow.api.collate import claim as claim_module
from accessionflow.api.collate import combine as combine_module
from accessionflow.api.staging import BUILD_NAME_DEFAULT
from accessionflow.api.tests.collate.runs import combine as combine_primary
from accessionflow.api.tests.collate.runs import make_dirs, stored, two_runs_of_s1
from accessionflow.api.tests.collate.skeletons import (
    ID_PATTERN,
    labels_of,
    write_inbox,
    write_skeleton,
)
from accessionflow.model.accession import Accession
from accessionflow.sources.folder.api import collate_secondary_accession_run

UID_1 = "20261202010000_aaaaaa"
UID_2 = "20261202013000_bbbbbb"
NOW = datetime(2026, 12, 2, 2, 0, tzinfo=UTC)  # 30 minutes after UID_2
QUIET = timedelta(minutes=10)


class Dirs(ty.NamedTuple):
    runs: Path
    output: Path
    errors: Path
    store: Path
    unprocessed: Path


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return Dirs(
        tmp_path / "secondary-runs",
        tmp_path / "out",
        tmp_path / "combine-errors",
        tmp_path / "store",
        tmp_path / "unprocessed",
    )


def _secondary_run(
    tmp_path: Path,
    dirs: Dirs,
    monkeypatch: pytest.MonkeyPatch,
    run_uid: str,
    *relpaths: str,
    glob: str = "{PatientID}/*.dat",
) -> list[str]:
    """Delivers one secondary collate run, with the given run UID"""
    inbox = write_inbox(tmp_path, *relpaths, inbox_name=f"inbox-{run_uid}")
    with monkeypatch.context() as patch:
        patch.setattr(claim_module, "make_run_uid", lambda: run_uid)
        return collate_secondary_accession_run(
            [inbox / r for r in relpaths],
            dirs.runs,
            tmp_path / "work",
            dirs.unprocessed,
            tmp_path / "collate-errors",
            dirs.store,
            File,
            glob,
            ID_PATTERN,
            source_roots=[inbox],
        )


def _combine(dirs: Dirs, **kwargs: ty.Any) -> list[str]:
    options: dict[str, ty.Any] = dict(now=NOW)
    options.update(kwargs)
    return combine_secondary_accession_runs(
        dirs.runs, dirs.output, dirs.errors, dirs.store, QUIET, "secondary", **options
    )


def _delivered(dirs: Dirs) -> list[str]:
    if not dirs.output.exists():
        return []
    return sorted(p.name for p in dirs.output.iterdir() if not p.name.startswith("__"))


def test_combine_secondary_accession_runs(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    s2 = write_skeleton(dirs.store, "s2", PatientID="P02")
    assert (
        _secondary_run(tmp_path, dirs, monkeypatch, UID_1, "P01/602.LISTMODE.dat") == []
    )
    assert (
        _secondary_run(tmp_path, dirs, monkeypatch, UID_2, "P01/602.COUNTRATE.dat")
        == []
    )

    assert _combine(dirs) == []

    assert _delivered(dirs) == [f"{s1}_secondary"]
    combined = Accession.load(dirs.output / f"{s1}_secondary")
    assert combined.labels == labels_of("s1")
    assert combined.run_uid == "secondary"
    assert sorted(combined.acquisitions["602"].resources) == ["COUNTRATE", "LISTMODE"]
    # The session's copy in the store is removed, the other session's is kept
    assert sorted(
        p.name for p in dirs.store.iterdir() if p.name != BUILD_NAME_DEFAULT
    ) == [s2]
    assert ListAccessionRuns(dirs.runs).act() == []
    assert not any((dirs.output / BUILD_NAME_DEFAULT).iterdir())
    assert not any((dirs.store / BUILD_NAME_DEFAULT).iterdir())


def test_combine_secondary_waits_for_the_quiet_period(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    _secondary_run(tmp_path, dirs, monkeypatch, UID_2, "P01/602.LISTMODE.dat")
    assert _combine(dirs, now=NOW - timedelta(minutes=25)) == []
    assert _delivered(dirs) == []
    assert (dirs.store / s1).exists()
    assert len(ListAccessionRuns(dirs.runs).act()) == 1


def test_combine_secondary_late_files_are_unmatched(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_skeleton(dirs.store, "s1", PatientID="P01")
    _secondary_run(tmp_path, dirs, monkeypatch, UID_1, "P01/602.LISTMODE.dat")
    assert _combine(dirs) == []
    # A file of the same session after its copy was removed matches nothing
    late = "20261202030000_cccccc"
    assert (
        _secondary_run(tmp_path, dirs, monkeypatch, late, "P01/603.LISTMODE.dat") == []
    )
    entries = json.loads((dirs.unprocessed / late / "unprocessed.json").read_text())
    assert [(e["reason"], e["detail"]) for e in entries] == [
        ("unmatched", "selected by no skeleton's glob")
    ]


def test_combine_secondary_removal_failure_moves_the_runs(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    _secondary_run(tmp_path, dirs, monkeypatch, UID_1, "P01/602.LISTMODE.dat")

    def fail(self: ty.Any, delivered_dir: Path, run_uid: str) -> None:
        raise OSError("store unavailable")

    monkeypatch.setattr(combine_module.RemoveMetadataSkeleton, "act", fail)
    (error,) = _combine(dirs)
    assert "store unavailable" in error
    assert _delivered(dirs) == [f"{s1}_secondary"]
    assert (dirs.store / s1).exists()
    (moved,) = dirs.errors.iterdir()
    assert (moved / ERROR_MANIFEST).exists()
    assert (moved / f"{s1}_{UID_1}").exists()


def test_combine_secondary_already_delivered_is_an_error(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    (dirs.output / f"{s1}_secondary").mkdir(parents=True)
    (dirs.output / f"{s1}_secondary" / "kept.txt").write_text("")
    _secondary_run(tmp_path, dirs, monkeypatch, UID_1, "P01/602.LISTMODE.dat")
    (error,) = _combine(dirs)
    assert "already in the output directory" in error
    assert [p.name for p in (dirs.output / f"{s1}_secondary").iterdir()] == ["kept.txt"]
    (moved,) = dirs.errors.iterdir()
    assert moved.name.startswith(f"{s1}_")
    assert (dirs.store / s1).exists()


@pytest.mark.parametrize(
    "store, quiet_period, label, match",
    [
        ("store", QUIET, "a_b", "Primary label"),
        ("store", timedelta(-1), "secondary", "negative"),
        (None, QUIET, "secondary", "metadata store is required"),
    ],
)
def test_combine_secondary_bad_arguments_change_nothing(
    tmp_path: Path,
    dirs: Dirs,
    monkeypatch: pytest.MonkeyPatch,
    store: str | None,
    quiet_period: timedelta,
    label: str,
    match: str,
) -> None:
    s1 = write_skeleton(dirs.store, "s1", PatientID="P01")
    _secondary_run(tmp_path, dirs, monkeypatch, UID_1, "P01/602.LISTMODE.dat")
    with pytest.raises(ValueError, match=match):
        combine_secondary_accession_runs(
            dirs.runs,
            dirs.output,
            dirs.errors,
            None if store is None else dirs.store,  # type: ignore[arg-type]
            quiet_period,
            label,
            now=NOW,
        )
    assert not dirs.output.exists()
    assert (dirs.store / s1).exists()
    assert len(ListAccessionRuns(dirs.runs).act()) == 1


def test_primary_then_secondary_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The primary collate and combine store a skeleton, which the secondary run matches
    files to, and the secondary combine delivers the secondary accession beside the
    primary one and removes the skeleton"""
    primary = make_dirs(tmp_path / "primary")
    two_runs_of_s1(tmp_path / "primary", primary, monkeypatch)
    assert combine_primary(primary) == []
    (name,) = stored(primary)
    skeleton = Accession.load(primary.store / name)
    # The session's own value in its metadata, which the secondary glob is filled from
    assert skeleton.metadata["sess"] == "s1"

    dirs = Dirs(
        tmp_path / "secondary-runs",
        primary.output,
        primary.errors,
        primary.store,
        tmp_path / "unprocessed",
    )
    assert (
        _secondary_run(
            tmp_path,
            dirs,
            monkeypatch,
            UID_1,
            "s1/602.LISTMODE.dat",
            glob="{sess}/*.dat",
        )
        == []
    )
    assert _combine(dirs) == []
    assert _delivered(dirs) == sorted([f"{name}_combined", f"{name}_secondary"])
    secondary = Accession.load(primary.output / f"{name}_secondary")
    assert secondary.labels == skeleton.labels
    assert stored(primary) == []
