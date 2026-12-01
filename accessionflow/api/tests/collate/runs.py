"""Making accession runs with the folder collate, and combining them, for the tests of
the combine steps and the combine API entry"""

import typing as ty
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fileformats.application import Json

from accessionflow.api import combine_primary_accession_runs
from accessionflow.api.collate import AccessionRunGroup, ListAccessionRuns
from accessionflow.api.collate import claim as claim_module
from accessionflow.api.staging import BUILD_NAME_DEFAULT
from accessionflow.helpers.arg_types import IDSpec, MetadataTable, PathMetadataPattern
from accessionflow.helpers.run_uid import staged_name
from accessionflow.sources.folder.api.collate_primary_accession_run import (
    collate_primary_accession_run,
)

LABEL_FIELDS = {"project": "project", "subject": "sess", "session": "visit"}
CONSTANT_LABELS = {"project": "P", "session": "V1"}
# The names the accession runs of each session are staged under: hashes of the labels
S1, S2, S3 = (
    staged_name({"project": "P", "subject": f"s{i}", "session": "V1"})
    for i in (1, 2, 3)
)
UID_1 = "20261126010000_aaaaaa"
UID_2 = "20261126013000_bbbbbb"
UID_3 = "20261126015500_cccccc"
NOW = datetime(2026, 11, 26, 2, 0, tzinfo=UTC)  # 5 minutes after UID_3


class Dirs(ty.NamedTuple):
    runs: Path
    output: Path
    errors: Path
    store: Path


def make_dirs(tmp_path: Path) -> Dirs:
    return Dirs(
        tmp_path / "runs",
        tmp_path / "out",
        tmp_path / "combine-errors",
        tmp_path / "store",
    )


def collate_run(
    tmp_path: Path,
    dirs: Dirs,
    monkeypatch: pytest.MonkeyPatch,
    run_uid: str,
    files: dict[str, str],
    table: str | None = None,
) -> None:
    """Delivers one collate run's accession runs, with the given run UID. ``table`` is
    the CSV of an accession table joined on 'Session'"""
    inbox = tmp_path / f"inbox-{run_uid}"
    paths = []
    for relpath, content in files.items():
        path = inbox / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        paths.append(path)
    tables = []
    if table is not None:
        table_path = tmp_path / f"table-{run_uid}.csv"
        table_path.write_text(table)
        tables = [MetadataTable(str(table_path), "accession", "Session=sess")]
    monkeypatch.setattr(claim_module, "make_run_uid", lambda: run_uid)
    errors = collate_primary_accession_run(
        paths,
        dirs.runs,
        tmp_path / "work",
        tmp_path / "unprocessed",
        tmp_path / "collate-errors",
        LABEL_FIELDS,
        datatypes=[Json],
        source_roots=[inbox],
        recursive=True,
        accession_uid_field=[IDSpec("sess")],
        acquisition_id_field=[IDSpec("name")],
        path_metadata=[PathMetadataPattern("{sess}/{name}.json", Json)],
        metadata_tables=tables,
        constant_labels=CONSTANT_LABELS,
    )
    assert errors == []
    monkeypatch.undo()


def group_of(dirs: Dirs, name: str = S1) -> AccessionRunGroup:
    (group,) = [g for g in ListAccessionRuns(dirs.runs).act() if g.name == name]
    return group


def two_runs_of_s1(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> AccessionRunGroup:
    collate_run(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    collate_run(tmp_path, dirs, monkeypatch, UID_2, {"s1/b.json": '{"b": 2}'})
    return group_of(dirs)


def combine(dirs: Dirs, **kwargs: ty.Any) -> list[str]:
    options: dict[str, ty.Any] = dict(now=NOW)
    options.update(kwargs)
    return combine_primary_accession_runs(
        dirs.runs,
        dirs.output,
        dirs.errors,
        dirs.store,
        timedelta(minutes=10),
        "combined",
        **options,
    )


def delivered(dirs: Dirs) -> list[str]:
    if not dirs.output.exists():
        return []
    return sorted(p.name for p in dirs.output.iterdir() if p.name != BUILD_NAME_DEFAULT)


def stored(dirs: Dirs) -> list[str]:
    """The names of the copies in the metadata store"""
    if not dirs.store.exists():
        return []
    return sorted(p.name for p in dirs.store.iterdir() if p.name != BUILD_NAME_DEFAULT)
