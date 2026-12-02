"""Tests of the combine steps (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1,
Combine, and ``prefect-migration-docs/ROADMAP.md``, Phase 1b). The combine API entry is
tested in ``api/tests/test_combine_primary_accession_api.py``"""

import json
import pickle
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fileformats.application import Json

from accessionflow.api.collate import (
    COMBINED_FROM_KEY,
    ERROR_MANIFEST,
    AccessionRunGroup,
    CombineAccessionRuns,
    DeliverCombined,
    ListAccessionRuns,
    RemoveMetadataSkeleton,
    ReserveBuildDir,
    SelectQuietGroups,
    StoreMetadataSkeleton,
    check_primary_label,
    remove_accession_runs,
)
from accessionflow.api.staging import BUILD_NAME_DEFAULT, prepare_build_dir
from accessionflow.api.tests.collate.collect import checked
from accessionflow.api.tests.collate.runs import (
    NOW,
    S1,
    S2,
    S3,
    UID_1,
    UID_2,
    UID_3,
    Dirs,
    make_dirs,
)
from accessionflow.api.tests.collate.runs import collate_run as _collate
from accessionflow.api.tests.collate.runs import group_of as _group
from accessionflow.api.tests.collate.runs import two_runs_of_s1 as _two_runs_of_s1
from accessionflow.helpers.remotes import LocalSessionListing
from accessionflow.model.accession import Accession


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return make_dirs(tmp_path)


# check_primary_label -------------------------------------------------------------


@pytest.mark.parametrize("label", ["combined", "v2", "Final-1"])
def test_check_primary_label_accepts(label: str) -> None:
    check_primary_label(label)


@pytest.mark.parametrize(
    "label", ["", "a.b", "a_b", "-a", "a b", "20261124010203_abc123"]
)
def test_check_primary_label_refuses(label: str) -> None:
    with pytest.raises(ValueError):
        check_primary_label(label)


# ListAccessionRuns and SelectQuietGroups --------------------------------------------


def test_list_accession_runs_groups_by_labels(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/b.json": "{}"})
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": "{}", "s2/c.json": "{}"})
    (dirs.runs / ".hidden_20261126010000_dddddd").mkdir()
    (dirs.runs / "not-an-accession-run").mkdir()
    (dirs.runs / f"{S3}_20261126010000_eeeeee.txt").write_text("a file")
    groups = ListAccessionRuns(dirs.runs).act()
    assert [g.name for g in groups] == sorted([S1, S2])  # sorted by name
    s1, s2 = sorted(groups, key=lambda g: [S1, S2].index(g.name))
    assert s1.name == S1
    assert [d.name for d in s1.run_dirs] == [f"{S1}_{UID_1}", f"{S1}_{UID_2}"]
    assert s1.newest == datetime(2026, 11, 26, 1, 30, tzinfo=UTC)
    assert (s2.name, len(s2.run_dirs)) == (S2, 1)
    assert pickle.loads(pickle.dumps(s1)) == s1


def test_list_accession_runs_missing_dir(tmp_path: Path) -> None:
    assert ListAccessionRuns(tmp_path / "missing").act() == []


def test_select_quiet_groups() -> None:
    def group(name: str, newest: datetime) -> AccessionRunGroup:
        return AccessionRunGroup(name, (), newest)

    old = group("old", NOW - timedelta(minutes=20))
    edge = group("edge", NOW - timedelta(minutes=10))
    recent = group("recent", NOW - timedelta(minutes=9))
    assert checked(SelectQuietGroups(timedelta(minutes=10))).act(
        [old, edge, recent], NOW
    ) == [
        old,
        edge,
    ]
    assert checked(SelectQuietGroups(timedelta(0))).act([old, edge, recent], NOW) == [
        old,
        edge,
        recent,
    ]


# CombineAccessionRuns ----------------------------------------------------------------


def test_combine_two_runs(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    combined = CombineAccessionRuns(dirs.errors).act(group)
    assert combined.labels == {"project": "P", "subject": "s1", "session": "V1"}
    assert combined.run_uid is None
    assert sorted(combined.acquisitions) == ["a", "b"]
    assert combined.metadata[COMBINED_FROM_KEY] == [
        f"{S1}_{UID_1}",
        f"{S1}_{UID_2}",
    ]
    # Path metadata saved with the accession runs' resources is carried over
    resource = next(iter(combined.acquisitions["b"].resources.values()))
    assert resource.metadata["name"] == "b"


def test_combine_identical_resource_kept_once(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 1}'})
    combined = CombineAccessionRuns(dirs.errors).act(_group(dirs))
    assert list(combined.acquisitions) == ["a"]
    assert len(combined.acquisitions["a"].resources) == 1


def test_combine_resource_clash(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 2}'})
    group = _group(dirs)
    with pytest.raises(Exception, match="(?i)clash|already"):
        CombineAccessionRuns(dirs.errors, "error").act(group)
    avoided = CombineAccessionRuns(dirs.errors, "avoid").act(group)
    assert len(avoided.acquisitions["a"].resources) == 2
    merged = CombineAccessionRuns(dirs.errors, "merge").act(group)
    (resource,) = merged.acquisitions["a"].resources.values()
    assert len(resource.fileset.fspaths) == 2
    overwritten = CombineAccessionRuns(dirs.errors, "overwrite").act(group)
    (resource,) = overwritten.acquisitions["a"].resources.values()
    assert json.loads(Path(resource.fileset.fspath).read_text()) == {"a": 2}


def test_combine_accession_table_metadata(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = "Session,Cohort\ns1,case\n"
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": "{}"}, table)
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/b.json": "{}"}, table)
    combined = CombineAccessionRuns(dirs.errors).act(_group(dirs))
    assert combined.metadata["Cohort"] == "case"


def test_combine_conflicting_metadata_raises(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(
        tmp_path,
        dirs,
        monkeypatch,
        UID_1,
        {"s1/a.json": "{}"},
        "Session,Cohort\ns1,case\n",
    )
    _collate(
        tmp_path,
        dirs,
        monkeypatch,
        UID_2,
        {"s1/b.json": "{}"},
        "Session,Cohort\ns1,control\n",
    )
    with pytest.raises(ValueError, match="Cohort"):
        CombineAccessionRuns(dirs.errors).act(_group(dirs))


# DeliverCombined, remove_accession_runs and the clean-up -------------------------


def test_deliver_combined(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    build_dir = prepare_build_dir(dirs.output, UID_3)
    delivered = checked(DeliverCombined(dirs.output, "combined")).act(
        CombineAccessionRuns(dirs.errors).act(group), group, build_dir
    )
    assert delivered == dirs.output / f"{S1}_combined"
    reloaded = Accession.load(delivered)
    assert reloaded.labels == {"project": "P", "subject": "s1", "session": "V1"}
    assert reloaded.run_uid == "combined"
    assert sorted(reloaded.acquisitions) == ["a", "b"]
    assert LocalSessionListing(delivered).labels == reloaded.labels
    # The accession runs are untouched until they are removed
    assert all(d.exists() for d in group.run_dirs)
    remove_accession_runs(group)
    assert not any(d.exists() for d in group.run_dirs)
    assert Accession.load(delivered).acquisitions["a"].resources  # files kept


def test_deliver_combined_existing_target_raises(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    (dirs.output / f"{S1}_combined").mkdir(parents=True)
    build_dir = prepare_build_dir(dirs.output, UID_3)
    with pytest.raises(FileExistsError, match="already in the output directory"):
        checked(DeliverCombined(dirs.output, "combined")).act(
            CombineAccessionRuns(dirs.errors).act(group), group, build_dir
        )


def test_deliver_combined_retry_after_crash(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An attempt that delivered the combined accession but crashed before removing the
    accession runs is recognised, so a retry only removes them"""
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    build_dir = prepare_build_dir(dirs.output, UID_3)
    first = checked(DeliverCombined(dirs.output, "combined")).act(
        CombineAccessionRuns(dirs.errors).act(group), group, build_dir
    )
    again = checked(DeliverCombined(dirs.output, "combined")).act(
        CombineAccessionRuns(dirs.errors).act(group), group, build_dir
    )
    assert again == first


def test_combine_clean_up_moves_a_failed_group(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    combine = CombineAccessionRuns(dirs.errors)
    combine.clean_up(group, UID_3, error=ValueError("clash"))
    moved = dirs.errors / f"{S1}_{UID_3}"
    assert sorted(p.name for p in moved.iterdir()) == sorted(
        [ERROR_MANIFEST] + [d.name for d in group.run_dirs]
    )
    record = json.loads((moved / ERROR_MANIFEST).read_text())
    assert (record["type"], record["message"]) == ("ValueError", "clash")
    assert not any(d.exists() for d in group.run_dirs)
    # Again, with the accession runs gone
    combine.clean_up(group, "20261126020000_eeeeee", error=ValueError("again"))
    assert [p.name for p in dirs.errors.iterdir()] == [moved.name]


@pytest.mark.parametrize("error", [None, KeyboardInterrupt()])
def test_combine_clean_up_leaves_a_group_that_didnt_fail(
    tmp_path: Path,
    dirs: Dirs,
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException | None,
) -> None:
    """Without an error, or after an interrupt, the accession runs stay for the next
    combine"""
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    CombineAccessionRuns(dirs.errors).clean_up(group, UID_3, error=error)
    assert all(d.exists() for d in group.run_dirs)
    assert not dirs.errors.exists()


def test_steps_check_their_configuration(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="negative"):
        SelectQuietGroups(timedelta(-1)).check_configuration()
    with pytest.raises(ValueError, match="Primary label"):
        DeliverCombined(tmp_path, "a_b").check_configuration()
    with pytest.raises(RuntimeError, match="check_configuration"):
        DeliverCombined(tmp_path, "combined").act(None, None, tmp_path)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="check_configuration"):
        SelectQuietGroups(timedelta(0)).act([])
    with pytest.raises(ValueError, match="metadata store is required"):
        StoreMetadataSkeleton(None).check_configuration()
    (tmp_path / "a-file").write_text("")
    with pytest.raises(ValueError, match="isn't a directory"):
        StoreMetadataSkeleton(tmp_path / "a-file").check_configuration()
    with pytest.raises(RuntimeError, match="check_configuration"):
        StoreMetadataSkeleton(tmp_path / "store").act(tmp_path, UID_3)


def test_reserve_build_dir(tmp_path: Path) -> None:
    reserve = checked(ReserveBuildDir(tmp_path / "out"))
    run_uid, build_dir = reserve.act()
    assert build_dir == tmp_path / "out" / BUILD_NAME_DEFAULT / run_uid
    assert build_dir.is_dir()
    reserve.clean_up(build_dir, error=ValueError("failed"))
    assert not build_dir.exists()


def test_checked_combine_steps_pickle(tmp_path: Path) -> None:
    steps = [
        ListAccessionRuns(tmp_path / "runs"),
        SelectQuietGroups(timedelta(minutes=10)),
        ReserveBuildDir(tmp_path / "out"),
        CombineAccessionRuns(tmp_path / "errors", on_resource_clash="avoid"),
        DeliverCombined(tmp_path / "out", "combined"),
        StoreMetadataSkeleton(tmp_path / "store"),
    ]
    for step in steps:
        step.check_configuration()
        copy = pickle.loads(pickle.dumps(step))
        assert copy == step
        assert copy._checked


def test_combine_accessions_keeps_the_metadata_collate_saved(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    # Fields in the files that collate didn't save, as with dont_read_metadata, one
    # of them clashing with a field from the path
    monkeypatch.setattr(
        Json,
        "read_metadata",
        lambda self, **kwargs: {"header": "x", "name": "from-header"},
        raising=False,
    )
    combined = CombineAccessionRuns(dirs.errors).act(group)
    resources = [
        resource
        for acquisition in combined.acquisitions.values()
        for resource in acquisition.resources.values()
    ]
    assert len(resources) == 2
    for resource in resources:
        assert "header" not in resource.metadata
        assert resource.metadata["name"] in ("a", "b")


# StoreMetadataSkeleton ------------------------------------------------------------


def _deliver_s1(tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Delivers the combined accession of S1's two accession runs"""
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    build_dir = prepare_build_dir(dirs.output, UID_3)
    return checked(DeliverCombined(dirs.output, "combined")).act(
        CombineAccessionRuns(dirs.errors).act(group), group, build_dir
    )


def _tree(directory: Path) -> list[str]:
    return sorted(str(p.relative_to(directory)) for p in directory.rglob("*"))


def test_store_metadata_skeleton(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered = _deliver_s1(tmp_path, dirs, monkeypatch)
    store = checked(StoreMetadataSkeleton(dirs.store))
    stored = store.act(delivered, UID_3)
    assert stored == dirs.store / S1
    # Only the metadata files, of the accession and of each acquisition
    assert _tree(stored) == sorted(
        ["__METADATA__.json", "a.", "a./__METADATA__.json"]
        + ["b.", "b./__METADATA__.json"]
    )
    reloaded = Accession.load(stored)
    assert reloaded.labels == {"project": "P", "subject": "s1", "session": "V1"}
    assert reloaded.run_uid is None
    assert sorted(reloaded.acquisitions) == ["a", "b"]
    assert all(not a.resources for a in reloaded.acquisitions.values())
    assert reloaded.metadata[COMBINED_FROM_KEY] == [
        f"{S1}_{UID_1}",
        f"{S1}_{UID_2}",
    ]
    # The delivered accession is untouched
    assert Accession.load(delivered).acquisitions["a"].resources
    store.clean_up(UID_3)
    assert not (dirs.store / BUILD_NAME_DEFAULT / UID_3).exists()
    assert sorted(p.name for p in dirs.store.iterdir()) == sorted(
        [BUILD_NAME_DEFAULT, S1]
    )


def test_store_metadata_skeleton_replaces_an_earlier_copy(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered = _deliver_s1(tmp_path, dirs, monkeypatch)
    store = checked(StoreMetadataSkeleton(dirs.store))
    first = store.act(delivered, UID_3)
    (first / "stale.json").write_text("{}")
    later_uid = "20261126020000_eeeeee"
    again = store.act(delivered, later_uid)
    assert again == first
    assert not (again / "stale.json").exists()
    assert "__METADATA__.json" in [p.name for p in again.iterdir()]
    # Neither the new copy nor the old one is left in the build directory
    assert list((dirs.store / BUILD_NAME_DEFAULT / later_uid).iterdir()) == []


def test_store_metadata_skeleton_keeps_the_old_copy_if_the_new_one_fails(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered = _deliver_s1(tmp_path, dirs, monkeypatch)
    store = checked(StoreMetadataSkeleton(dirs.store))
    first = store.act(delivered, UID_3)
    (first / "old.json").write_text("{}")
    later_uid = "20261126020000_eeeeee"
    real_rename = Path.rename

    def rename(self: Path, target: Path) -> Path:
        # Only the new copy's rename into the store fails
        if self.parent.name == later_uid and self.name == S1:
            raise OSError("rename failed")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="rename failed"):
        store.act(delivered, later_uid)
    assert (first / "old.json").exists()
    store.clean_up(later_uid, error=OSError("rename failed"))
    assert not (dirs.store / BUILD_NAME_DEFAULT / later_uid).exists()


def test_store_metadata_skeleton_clean_up_with_nothing_to_remove(
    tmp_path: Path,
) -> None:
    StoreMetadataSkeleton(tmp_path / "store").clean_up(UID_3)
    StoreMetadataSkeleton(None).clean_up(UID_3)
    assert not (tmp_path / "store").exists()


# RemoveMetadataSkeleton -------------------------------------------------------------


def test_remove_metadata_skeleton(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    delivered = _deliver_s1(tmp_path, dirs, monkeypatch)
    checked(StoreMetadataSkeleton(dirs.store)).act(delivered, UID_3)
    (dirs.store / "other").mkdir()  # another session's copy
    remove = checked(RemoveMetadataSkeleton(dirs.store))
    later_uid = "20261126020000_eeeeee"
    # The secondary accession's name has the same hash as the primary's
    assert remove.act(dirs.output / f"{S1}_secondary", later_uid) == dirs.store / S1
    assert not (dirs.store / S1).exists()
    assert (dirs.store / "other").exists()
    assert list((dirs.store / BUILD_NAME_DEFAULT / later_uid).iterdir()) == []
    # Again, with no copy left
    assert remove.act(dirs.output / f"{S1}_secondary", later_uid) is None
    remove.clean_up(later_uid)
    assert not (dirs.store / BUILD_NAME_DEFAULT / later_uid).exists()
    remove.clean_up(later_uid)  # nothing left to clean up


def test_remove_metadata_skeleton_checks_its_configuration(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="metadata store is required"):
        RemoveMetadataSkeleton(None).check_configuration()
    with pytest.raises(RuntimeError, match="check_configuration"):
        RemoveMetadataSkeleton(tmp_path).act(tmp_path / f"{S1}_secondary", UID_3)
    RemoveMetadataSkeleton(None).clean_up(UID_3)
    copy = pickle.loads(pickle.dumps(checked(RemoveMetadataSkeleton(tmp_path))))
    assert copy == RemoveMetadataSkeleton(tmp_path)
    assert copy._checked
