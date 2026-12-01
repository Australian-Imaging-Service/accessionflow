"""Tests of the accession combiner (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1,
Combine)"""

import json
import pickle
import typing as ty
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
    ReserveBuildDir,
    SelectQuietGroups,
    check_primary_label,
    combine_accession_runs,
    remove_accession_runs,
)
from accessionflow.api.collate import claim as claim_module
from accessionflow.api.staging import BUILD_NAME_DEFAULT, prepare_build_dir
from accessionflow.api.tests.collate.collect import checked
from accessionflow.helpers.arg_types import IDSpec, MetadataTable, PathMetadataPattern
from accessionflow.helpers.remotes import LocalSessionListing
from accessionflow.helpers.run_uid import staged_name
from accessionflow.model import accession as accession_module
from accessionflow.model.accession import Accession
from accessionflow.sources.folder.api.collate_accession_run import collate_accession_run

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


@pytest.fixture
def dirs(tmp_path: Path) -> Dirs:
    return Dirs(tmp_path / "runs", tmp_path / "out", tmp_path / "combine-errors")


def _collate(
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
    errors = collate_accession_run(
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


def _group(dirs: Dirs, name: str = S1) -> AccessionRunGroup:
    (group,) = [g for g in ListAccessionRuns(dirs.runs).act() if g.name == name]
    return group


def _two_runs_of_s1(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> AccessionRunGroup:
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/b.json": '{"b": 2}'})
    return _group(dirs)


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
    ]
    for step in steps:
        step.check_configuration()
        copy = pickle.loads(pickle.dumps(step))
        assert copy == step
        assert copy._checked


# combine_accession_runs ------------------------------------------------------------


def _combine(dirs: Dirs, **kwargs: ty.Any) -> list[str]:
    options: dict[str, ty.Any] = dict(now=NOW)
    options.update(kwargs)
    return combine_accession_runs(
        dirs.runs,
        dirs.output,
        dirs.errors,
        timedelta(minutes=10),
        "combined",
        **options,
    )


def _delivered(dirs: Dirs) -> list[str]:
    if not dirs.output.exists():
        return []
    return sorted(p.name for p in dirs.output.iterdir() if p.name != BUILD_NAME_DEFAULT)


def test_combine_accession_runs_quiet_and_recent(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_runs_of_s1(tmp_path, dirs, monkeypatch)  # quiet since 01:30
    _collate(tmp_path, dirs, monkeypatch, UID_3, {"s2/c.json": "{}"})  # 01:55, recent
    assert _combine(dirs) == []
    assert _delivered(dirs) == [f"{S1}_combined"]
    assert [g.name for g in ListAccessionRuns(dirs.runs).act()] == [S2]
    assert not any((dirs.output / BUILD_NAME_DEFAULT).iterdir())
    # Later, s2 is quiet too
    assert _combine(dirs, now=NOW + timedelta(minutes=10)) == []
    assert _delivered(dirs) == sorted([f"{S1}_combined", f"{S2}_combined"])
    assert ListAccessionRuns(dirs.runs).act() == []


def test_combine_accession_runs_failed_group_moved_to_errors(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 2}'})
    _collate(tmp_path, dirs, monkeypatch, UID_1.replace("a", "f"), {"s2/c.json": "{}"})
    (error,) = _combine(dirs)
    assert S1 in error
    assert _delivered(dirs) == [f"{S2}_combined"]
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
        _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
        _collate(tmp_path, dirs, monkeypatch, UID_2, {"s2/b.json": '{"b": 2}'})
        (group,) = ListAccessionRuns(dirs.runs).act()
        assert group.name == collided
        with pytest.raises(ValueError, match="but have different labels"):
            CombineAccessionRuns(dirs.errors).act(group)
        (error,) = _combine(dirs)
    assert "different labels" in error
    assert _delivered(dirs) == []
    (moved,) = dirs.errors.iterdir()
    assert moved.name.startswith(f"{collided}_")


def test_combine_accession_runs_raise_errors(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_1, {"s1/a.json": '{"a": 1}'})
    _collate(tmp_path, dirs, monkeypatch, UID_2, {"s1/a.json": '{"a": 2}'})
    with pytest.raises(Exception):
        _combine(dirs, raise_errors=True)
    assert len(list(dirs.errors.iterdir())) == 1
    assert not any((dirs.output / BUILD_NAME_DEFAULT).iterdir())


def test_combine_accession_runs_nothing_quiet_creates_nothing(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    _collate(tmp_path, dirs, monkeypatch, UID_3, {"s1/a.json": "{}"})
    assert _combine(dirs) == []
    assert not dirs.output.exists()
    assert not dirs.errors.exists()


def test_combine_accession_runs_arrival_during_combine_waits(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An accession run delivered after the listing is left for the next combine"""
    _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    real_act = ListAccessionRuns.act
    late = "20261126015900_dddddd"

    def list_then_deliver(self: ListAccessionRuns) -> list[AccessionRunGroup]:
        groups = real_act(self)
        # _collate undoes the monkeypatches, so only this listing delivers late
        _collate(tmp_path, dirs, monkeypatch, late, {"s1/z.json": "{}"})
        return groups

    monkeypatch.setattr(ListAccessionRuns, "act", list_then_deliver)
    assert _combine(dirs) == []
    assert _delivered(dirs) == [f"{S1}_combined"]
    (left,) = ListAccessionRuns(dirs.runs).act()
    assert [d.name for d in left.run_dirs] == [f"{S1}_{late}"]


def test_combine_accession_runs_bad_arguments_change_nothing(
    tmp_path: Path, dirs: Dirs, monkeypatch: pytest.MonkeyPatch
) -> None:
    group = _two_runs_of_s1(tmp_path, dirs, monkeypatch)
    with pytest.raises(ValueError, match="Primary label"):
        combine_accession_runs(
            dirs.runs, dirs.output, dirs.errors, timedelta(0), "a_b", now=NOW
        )
    with pytest.raises(ValueError, match="negative"):
        combine_accession_runs(
            dirs.runs, dirs.output, dirs.errors, timedelta(-1), "combined", now=NOW
        )
    assert all(d.exists() for d in group.run_dirs)
    assert not dirs.output.exists()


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
