"""Tests of the combine API entry, `combine_primary_accession_runs` (see
``prefect-migration-docs/ROADMAP.md``, Phase 1b, and ``CHANGELOG.md``, Phase 1c, P2). Its
steps are tested in ``api/tests/collate/test_combine.py``"""

import shutil
import typing as ty
from datetime import timedelta
from pathlib import Path

import pytest

from accessionflow.api import combine_primary_accession_runs
from accessionflow.api.collate import (
    COMBINED_FROM_KEY,
    ERROR_MANIFEST,
    AccessionRunGroup,
    CombineAccessionRuns,
    ListAccessionRuns,
)
from accessionflow.api.staging import BUILD_NAME_DEFAULT
from accessionflow.api.tests.collate.runs import (
    NOW,
    S1,
    S2,
    UID_1,
    UID_2,
    UID_3,
    Dirs,
    collate_run,
    combine,
    delivered,
    make_dirs,
    stored,
    two_runs_of_s1,
)
from accessionflow.model import accession as accession_module
from accessionflow.model.accession import Accession


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return make_dirs(tmp_path)


def test_combine_primary_accession_runs_quiet_and_recent(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_runs_of_s1(tmp_path, dirs, monkeypatch)  # quiet since 01:30
    collate_run(
        tmp_path, dirs, monkeypatch, UID_3, {"s2/c.json": "{}"}
    )  # 01:55, recent
    assert combine(dirs) == []
    assert delivered(dirs) == [f"{S1}_combined"]
    assert stored(dirs) == [S1]
    assert [g.name for g in ListAccessionRuns(dirs.runs).act()] == [S2]
    assert not any((dirs.output / BUILD_NAME_DEFAULT).iterdir())
    assert not any((dirs.store / BUILD_NAME_DEFAULT).iterdir())
    # Later, s2 is quiet too
    assert combine(dirs, now=NOW + timedelta(minutes=10)) == []
    assert delivered(dirs) == sorted([f"{S1}_combined", f"{S2}_combined"])
    assert stored(dirs) == sorted([S1, S2])
    assert ListAccessionRuns(dirs.runs).act() == []


def test_combine_primary_accession_runs_failed_group_moved_to_errors(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    collate_run(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    collate_run(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 2}'})
    collate_run(
        tmp_path, dirs, monkeypatch, UID_1.replace("a", "f"), {"s2/c.json": "{}"}
    )
    (error,) = combine(dirs)
    assert S1 in error
    assert delivered(dirs) == [f"{S2}_combined"]
    (moved,) = dirs.errors.iterdir()
    assert moved.name.startswith(f"{S1}_")
    assert (moved / ERROR_MANIFEST).exists()
    assert ListAccessionRuns(dirs.runs).act() == []


def test_combine_refuses_a_hash_collision(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Accession runs are grouped by their name, a hash of their labels. Two sessions
    whose labels hashed to the same name would be merged, so a group whose labels differ
    is refused and moved to the error directory"""
    collided = "0" * 16
    with pytest.MonkeyPatch.context() as patch:
        # Every set of labels gets the same name, as a collision would give
        patch.setattr(accession_module, "staged_name", lambda labels: collided)
        collate_run(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
        collate_run(tmp_path, dirs, monkeypatch, UID_2, {"s2/b.json": '{"b": 2}'})
        (group,) = ListAccessionRuns(dirs.runs).act()
        assert group.name == collided
        with pytest.raises(ValueError, match="but have different labels"):
            CombineAccessionRuns(dirs.errors).act(group)
        (error,) = combine(dirs)
    assert "different labels" in error
    assert delivered(dirs) == []
    (moved,) = dirs.errors.iterdir()
    assert moved.name.startswith(f"{collided}_")


def test_combine_primary_accession_runs_raise_errors(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    collate_run(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    collate_run(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 2}'})
    with pytest.raises(Exception):
        combine(dirs, raise_errors=True)
    assert len(list(dirs.errors.iterdir())) == 1
    assert not any((dirs.output / BUILD_NAME_DEFAULT).iterdir())


def test_combine_primary_accession_runs_nothing_quiet_creates_nothing(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    collate_run(tmp_path, dirs, monkeypatch, UID_3, {"s1/a.json": "{}"})
    assert combine(dirs) == []
    assert not dirs.output.exists()
    assert not dirs.errors.exists()
    assert not dirs.store.exists()


def test_combine_primary_accession_runs_arrival_during_combine_waits(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An accession run delivered after the listing is left for the next combine"""
    two_runs_of_s1(tmp_path, dirs, monkeypatch)
    real_act = ListAccessionRuns.act
    late = "20261126015900_dddddd"

    def list_then_deliver(self: ListAccessionRuns) -> list[AccessionRunGroup]:
        groups = real_act(self)
        # _collate undoes the monkeypatches, so only this listing delivers late
        collate_run(tmp_path, dirs, monkeypatch, late, {"s1/z.json": "{}"})
        return groups

    monkeypatch.setattr(ListAccessionRuns, "act", list_then_deliver)
    assert combine(dirs) == []
    assert delivered(dirs) == [f"{S1}_combined"]
    (left,) = ListAccessionRuns(dirs.runs).act()
    assert [d.name for d in left.run_dirs] == [f"{S1}_{late}"]


def test_combine_primary_accession_runs_bad_arguments_change_nothing(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = two_runs_of_s1(tmp_path, dirs, monkeypatch)
    bad: list[tuple[str, ty.Any, timedelta, str]] = [
        ("Primary label", dirs.store, timedelta(0), "a_b"),
        ("negative", dirs.store, timedelta(-1), "combined"),
        ("metadata store is required", None, timedelta(0), "combined"),
    ]
    for match, store, quiet_period, primary_label in bad:
        with pytest.raises(ValueError, match=match):
            combine_primary_accession_runs(
                dirs.runs,
                dirs.output,
                dirs.errors,
                store,
                quiet_period,
                primary_label,
                now=NOW,
            )
    assert all(d.exists() for d in group.run_dirs)
    assert not dirs.output.exists()
    assert not dirs.store.exists()


def test_combine_primary_accession_runs_stores_the_metadata(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A metadata-only copy of each combined accession is kept in the metadata store,
    named by its labels alone, and a later combine of the same session replaces it
    (Phase 1c, P3)"""
    two_runs_of_s1(tmp_path, dirs, monkeypatch)
    assert combine(dirs) == []
    copy = Accession.load(dirs.store / S1)
    assert copy.labels == Accession.load(dirs.output / f"{S1}_combined").labels
    assert sorted(copy.acquisitions) == ["a", "b"]
    assert all(not a.resources for a in copy.acquisitions.values())
    assert copy.metadata[COMBINED_FROM_KEY] == [f"{S1}_{UID_1}", f"{S1}_{UID_2}"]

    # A later stage consumes the delivered accession, then more files arrive for the
    # session
    shutil.rmtree(dirs.output / f"{S1}_combined")
    late = "20261126030000_dddddd"
    collate_run(tmp_path, dirs, monkeypatch, late, {"s1/c.json": '{"c": 3}'})
    assert combine(dirs, now=NOW + timedelta(hours=2)) == []
    assert stored(dirs) == [S1]
    copy = Accession.load(dirs.store / S1)
    assert copy.metadata[COMBINED_FROM_KEY] == [f"{S1}_{late}"]
    assert sorted(copy.acquisitions) == ["c"]


def test_combine_primary_accession_runs_store_failure_moves_the_runs(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the metadata can't be stored, the group's accession runs are moved to the
    error directory, and the combined accession stays delivered"""
    group = two_runs_of_s1(tmp_path, dirs, monkeypatch)

    def fail(cls: type[Accession], session_dir: Path, dest: Path) -> Path:
        raise OSError("store unavailable")

    monkeypatch.setattr(Accession, "copy_metadata_skeleton", classmethod(fail))
    (error,) = combine(dirs)
    assert "store unavailable" in error
    assert delivered(dirs) == [f"{S1}_combined"]
    assert stored(dirs) == []
    (moved,) = dirs.errors.iterdir()
    assert sorted(p.name for p in moved.iterdir()) == sorted(
        [ERROR_MANIFEST] + [d.name for d in group.run_dirs]
    )
    assert not (dirs.store / BUILD_NAME_DEFAULT).exists() or not any(
        (dirs.store / BUILD_NAME_DEFAULT).iterdir()
    )
