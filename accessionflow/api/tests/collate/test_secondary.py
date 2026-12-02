"""Tests of the steps that match a run's secondary files to the skeletons in the
metadata store, and build them into secondary accession runs (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S1 and S2)"""

import logging
import pickle
import typing as ty
from pathlib import Path

import pytest
from fileformats.generic import File

from accessionflow.api.collate import (
    BuildSecondaryAccessionRuns,
    ClaimedFiles,
    DeliverAccessionRuns,
    ListMetadataSkeletons,
    MatchedFile,
    MatchSecondaryFiles,
    SecondaryAccessionRuns,
    SecondaryMatches,
)
from accessionflow.api.tests.collate.collect import checked
from accessionflow.api.tests.collate.skeletons import (
    ID_PATTERN,
    RUN_UID,
)
from accessionflow.api.tests.collate.skeletons import claim_files as _claim
from accessionflow.api.tests.collate.skeletons import labels_of as _labels
from accessionflow.api.tests.collate.skeletons import write_skeleton as _skeleton
from accessionflow.helpers.run_uid import staged_name


def _match(
    claimed: ClaimedFiles,
    store: Path,
    glob: str = "{PatientID}/*.dat",
    identity_pattern: str = ID_PATTERN,
    **kwargs: ty.Any,
) -> SecondaryMatches:
    skeletons = checked(ListMetadataSkeletons(store)).act()
    return checked(MatchSecondaryFiles(File, glob, identity_pattern, **kwargs)).act(
        claimed, skeletons
    )


def _summary(
    matches: SecondaryMatches, claimed: ClaimedFiles
) -> dict[str, list[tuple[str, str, str | None, str]]]:
    """The matched files of each skeleton, as (original path relative to the claim's
    base, acquisition ID, type, resource)"""
    return {
        name: [
            (
                f.original.relative_to(claimed.base).as_posix(),
                f.acquisition_id,
                f.acquisition_type,
                f.resource,
            )
            for f in files
        ]
        for name, files in matches.matched.items()
    }


# ListMetadataSkeletons -------------------------------------------------------------


def test_list_metadata_skeletons(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    s2 = _skeleton(store, "s2", PatientID="P02")
    # Not skeletons
    (store / "__build__" / RUN_UID / s1).mkdir(parents=True)
    (store / f".{s1}").mkdir()
    (store / f"{s1}_combined").mkdir()
    (store / "notes.txt").write_text("")
    # A skeleton that can't be loaded: its metadata holds no labels
    broken = staged_name(_labels("s3"))
    (store / broken).mkdir()
    (store / broken / "__METADATA__.json").write_text("{}")
    caplog.set_level(logging.ERROR)

    skeletons = checked(ListMetadataSkeletons(store)).act()

    assert [s.staging_dirname() for s in skeletons] == sorted([s1, s2])
    assert {s.labels["subject"] for s in skeletons} == {"s1", "s2"}
    assert all(s.acquisitions == {} for s in skeletons)
    assert broken in caplog.text


def test_list_metadata_skeletons_missing_store(tmp_path: Path) -> None:
    assert checked(ListMetadataSkeletons(tmp_path / "store")).act() == []


def test_list_metadata_skeletons_checks_its_configuration(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="metadata store is required"):
        ListMetadataSkeletons(None).check_configuration()
    (tmp_path / "a-file").write_text("")
    with pytest.raises(ValueError, match="isn't a directory"):
        ListMetadataSkeletons(tmp_path / "a-file").check_configuration()
    with pytest.raises(RuntimeError, match="check_configuration"):
        ListMetadataSkeletons(tmp_path).act()


# MatchSecondaryFiles ---------------------------------------------------------------


def test_match_relative_glob(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    s2 = _skeleton(store, "s2", PatientID="P02")
    claimed = _claim(
        tmp_path,
        "P01/602.LISTMODE.dat",
        "P01/602.COUNTRATE.dat",
        "P02/603.LISTMODE.dat",
        "P99/604.LISTMODE.dat",
    )
    matches = _match(claimed, store)
    assert _summary(matches, claimed) == {
        s1: [
            ("P01/602.COUNTRATE.dat", "602", None, "COUNTRATE"),
            ("P01/602.LISTMODE.dat", "602", None, "LISTMODE"),
        ],
        s2: [("P02/603.LISTMODE.dat", "603", None, "LISTMODE")],
    }
    (matched,) = matches.matched[s2]
    assert matched.claimed == claimed.files_dir / "P02" / "603.LISTMODE.dat"
    assert matched.original == claimed.base / "P02" / "603.LISTMODE.dat"
    assert isinstance(matched.fileset, File)
    assert matched.fileset.fspath == matched.claimed
    unknown = claimed.files_dir / "P99" / "604.LISTMODE.dat"
    assert matches.unmatched == {unknown: "selected by no skeleton's glob"}
    assert matches.skipped == {}


def test_match_absolute_glob(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "P02/603.LISTMODE.dat")
    matches = _match(
        claimed, store, glob=str(tmp_path / "inbox") + "/{PatientID}/*.dat"
    )
    assert _summary(matches, claimed) == {
        s1: [("P01/602.LISTMODE.dat", "602", None, "LISTMODE")]
    }
    assert list(matches.unmatched) == [claimed.files_dir / "P02" / "603.LISTMODE.dat"]


def test_match_absolute_glob_outside_the_claim_selects_nothing(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat")
    elsewhere = tmp_path / "elsewhere" / "P01"
    elsewhere.mkdir(parents=True)
    (elsewhere / "602.LISTMODE.dat").write_text("")
    matches = _match(
        claimed, store, glob=str(tmp_path / "elsewhere") + "/{PatientID}/*.dat"
    )
    assert matches.matched == {}
    assert len(matches.unmatched) == 1


def test_match_file_selected_by_two_skeletons(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01", Site="A")
    s2 = _skeleton(store, "s2", PatientID="P01", Site="B")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "A/603.LISTMODE.dat")
    matches = _match(claimed, store, glob="{PatientID}/*.dat")
    assert matches.matched == {}
    reason = matches.unmatched[claimed.files_dir / "P01" / "602.LISTMODE.dat"]
    assert "more than one skeleton" in reason
    assert s1 in reason and s2 in reason
    # The skeletons' other files are still matched
    matches = _match(claimed, store, glob="{Site}/*.dat")
    assert _summary(matches, claimed) == {
        s1: [("A/603.LISTMODE.dat", "603", None, "LISTMODE")]
    }


def test_match_identity_pattern_not_matching(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "P01/notes.dat")
    matches = _match(claimed, store)
    assert _summary(matches, claimed) == {
        s1: [("P01/602.LISTMODE.dat", "602", None, "LISTMODE")]
    }
    reason = matches.unmatched[claimed.files_dir / "P01" / "notes.dat"]
    assert "did not match file path" in reason
    assert str(claimed.base / "P01" / "notes.dat") in reason


def test_match_identity_pattern_type_group(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.PET.LISTMODE.dat")
    matches = _match(
        claimed,
        store,
        identity_pattern=r".*/(?P<id>\d+)\.(?P<type>\w+)\.(?P<resource>\w+)\.dat",
    )
    assert _summary(matches, claimed) == {
        s1: [("P01/602.PET.LISTMODE.dat", "602", "PET", "LISTMODE")]
    }


def test_match_skips_a_skeleton_that_cant_fill_the_glob(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    s2 = _skeleton(store, "s2")  # no PatientID
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "P02/603.LISTMODE.dat")
    caplog.set_level(logging.WARNING)
    matches = _match(claimed, store)
    assert list(matches.matched) == [s1]
    assert list(matches.skipped) == [s2]
    assert "PatientID" in matches.skipped[s2]
    assert s2 in caplog.text
    assert list(matches.unmatched) == [claimed.files_dir / "P02" / "603.LISTMODE.dat"]


def test_match_spaces_to_underscores(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientName="Family Name")
    claimed = _claim(tmp_path, "Family_Name/602.LISTMODE.dat")
    assert _match(claimed, store, glob="{PatientName}/*.dat").matched == {}
    matches = _match(
        claimed, store, glob="{PatientName}/*.dat", spaces_to_underscores=True
    )
    assert list(matches.matched) == [s1]


def test_match_recursive_glob(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/raw/day1/602.LISTMODE.dat")
    matches = _match(claimed, store, glob="{PatientID}/**/*.dat")
    assert _summary(matches, claimed) == {
        s1: [("P01/raw/day1/602.LISTMODE.dat", "602", None, "LISTMODE")]
    }


def test_match_input_folder_with_glob_characters(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", inbox_name="in[1]")
    assert list(_match(claimed, store).matched) == [s1]
    absolute = str(tmp_path / "in[1]") + "/{PatientID}/*.dat"
    assert list(_match(claimed, store, glob=absolute).matched) == [s1]


def test_match_checks_its_configuration(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="can't be empty"):
        MatchSecondaryFiles(File, "", ID_PATTERN).check_configuration()
    with pytest.raises(ValueError, match="no named group 'resource'"):
        MatchSecondaryFiles(File, "*.dat", r"(?P<id>\d+)").check_configuration()
    with pytest.raises(ValueError, match="isn't a valid regular expression"):
        MatchSecondaryFiles(File, "*.dat", r"(?P<id>").check_configuration()
    with pytest.raises(RuntimeError, match="check_configuration"):
        MatchSecondaryFiles(File, "*.dat", ID_PATTERN).act(
            None,  # type: ignore[arg-type]
            [],
        )


def test_match_datatype_from_mime_name() -> None:
    assert MatchSecondaryFiles("generic/file", "*.dat", ID_PATTERN).datatype is File


def test_secondary_steps_and_results_pickle(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "P02/603.LISTMODE.dat")
    steps: list[ty.Any] = [
        ListMetadataSkeletons(store),
        MatchSecondaryFiles(File, "{PatientID}/*.dat", ID_PATTERN),
    ]
    for step in steps:
        step.check_configuration()
        copy = pickle.loads(pickle.dumps(step))
        assert copy == step
        assert copy._checked
    matches = _match(claimed, store)
    copy = pickle.loads(pickle.dumps(matches))
    assert copy == matches
    (matched,) = next(iter(copy.matched.values()))
    assert isinstance(matched, MatchedFile)
    # The copied step still matches, with the pattern it compiled
    restored = pickle.loads(pickle.dumps(steps[1]))
    skeletons = steps[0].act()
    assert restored.act(claimed, skeletons) == matches


# BuildSecondaryAccessionRuns and DeliverAccessionRuns --------------------------------


def _build(
    claimed: ClaimedFiles,
    store: Path,
    identity_pattern: str = ID_PATTERN,
    **kwargs: ty.Any,
) -> SecondaryAccessionRuns:
    skeletons = checked(ListMetadataSkeletons(store)).act()
    matches = _match(claimed, store, identity_pattern=identity_pattern)
    return checked(BuildSecondaryAccessionRuns(**kwargs)).act(
        matches, skeletons, RUN_UID
    )


def test_build_secondary_accession_runs(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(
        store,
        "s1",
        acquisitions={
            "602": ("PET_SWB", {"SeriesDescription": "PET SWB", "Modality": "PT"}),
            "1": ("Topogram", {"SeriesDescription": "Topogram"}),
        },
        PatientID="P01",
        StudyDate="20261202",
        __combined_from__=["x_20261201000000_aaaaaa"],
    )
    s2 = _skeleton(store, "s2", PatientID="P02")
    claimed = _claim(
        tmp_path,
        "P01/602.LISTMODE.dat",
        "P01/602.COUNTRATE.dat",
        "P01/900.SINO.dat",
        "P02/603.LISTMODE.dat",
    )
    built = _build(claimed, store)
    assert built.unbuilt == {}
    assert built.errors == ()
    # Sorted by name
    assert [a.staging_dirname() for a in built.accessions] == sorted(
        [f"{s1}_{RUN_UID}", f"{s2}_{RUN_UID}"]
    )
    run1 = next(a for a in built.accessions if a.labels["subject"] == "s1")
    assert run1.labels == _labels("s1")
    assert run1.uid == "uid-s1"
    assert run1.run_uid == RUN_UID
    # Only the acquisitions with files, the skeleton's with its type and metadata
    assert sorted(run1.acquisitions) == ["602", "900"]
    pet = run1.acquisitions["602"]
    assert pet.type == "PET_SWB"
    assert sorted(pet.resources) == ["COUNTRATE", "LISTMODE"]
    assert pet.metadata["SeriesDescription"] == "PET SWB"
    assert pet.metadata["Modality"] == "PT"
    new = run1.acquisitions["900"]
    assert new.type == "900"
    assert list(new.resources) == ["SINO"]
    # The skeleton's metadata, but not the primary accession runs it was combined from
    assert run1.metadata["StudyDate"] == "20261202"
    assert "__combined_from__" not in run1.metadata


def test_build_secondary_type_from_the_pattern(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", acquisitions={"602": ("PET", {})}, PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.PET.LISTMODE.dat", "P01/900.RAW.SINO.dat")
    built = _build(
        claimed,
        store,
        identity_pattern=r".*/(?P<id>\d+)\.(?P<type>\w+)\.(?P<resource>\w+)\.dat",
    )
    (run,) = built.accessions
    assert run.acquisitions["602"].type == "PET"
    assert run.acquisitions["900"].type == "RAW"


def test_build_secondary_type_clash_leaves_the_file(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", acquisitions={"602": ("PET", {})}, PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.CT.LISTMODE.dat", "P01/900.RAW.SINO.dat")
    built = _build(
        claimed,
        store,
        identity_pattern=r".*/(?P<id>\d+)\.(?P<type>\w+)\.(?P<resource>\w+)\.dat",
    )
    (run,) = built.accessions
    assert sorted(run.acquisitions) == ["900"]
    clashed = claimed.files_dir / "P01" / "602.CT.LISTMODE.dat"
    assert list(built.unbuilt) == [clashed]
    assert "'CT'" in built.unbuilt[clashed] and "'PET'" in built.unbuilt[clashed]
    assert s1 in built.unbuilt[clashed]
    (error,) = built.errors
    assert "602.CT.LISTMODE.dat" in error


def test_build_secondary_all_files_clash(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", acquisitions={"602": ("PET", {})}, PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.CT.LISTMODE.dat")
    built = _build(
        claimed,
        store,
        identity_pattern=r".*/(?P<id>\d+)\.(?P<type>\w+)\.(?P<resource>\w+)\.dat",
    )
    assert built.accessions == ()
    assert len(built.unbuilt) == 1


def test_build_secondary_resource_clash_leaves_the_skeleton(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    s2 = _skeleton(store, "s2", PatientID="P02")
    # Two files of acquisition 602's LISTMODE resource
    claimed = _claim(
        tmp_path,
        "P01/602.LISTMODE.dat",
        "P01/a/602.LISTMODE.dat",
        "P02/603.LISTMODE.dat",
    )
    skeletons = checked(ListMetadataSkeletons(store)).act()
    matches = _match(claimed, store, glob="{PatientID}/**/*.dat")
    built = checked(BuildSecondaryAccessionRuns()).act(matches, skeletons, RUN_UID)
    assert [a.staging_dirname() for a in built.accessions] == [f"{s2}_{RUN_UID}"]
    assert sorted(built.unbuilt) == sorted(f.claimed for f in matches.matched[s1])
    (error,) = built.errors
    assert s1 in error
    # With another policy, both are kept
    built = checked(BuildSecondaryAccessionRuns("avoid")).act(
        matches, skeletons, RUN_UID
    )
    assert len(built.accessions) == 2
    assert built.unbuilt == {}


def test_deliver_accession_runs_clean_up(tmp_path: Path) -> None:
    deliver = checked(DeliverAccessionRuns(tmp_path / "runs"))
    build_dir = tmp_path / "runs" / "__build__" / RUN_UID
    build_dir.mkdir(parents=True)
    deliver.clean_up(RUN_UID, error=ValueError("failed"))
    assert not build_dir.exists()


def test_built_secondary_steps_and_results_pickle(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", acquisitions={"602": ("PET", {})}, PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat")
    for step in (
        BuildSecondaryAccessionRuns("avoid"),
        DeliverAccessionRuns(tmp_path / "runs"),
    ):
        step.check_configuration()
        copy = pickle.loads(pickle.dumps(step))
        assert copy == step
    built = _build(claimed, store)
    copy = pickle.loads(pickle.dumps(built))
    (run,) = copy.accessions
    assert run.staging_dirname() == built.accessions[0].staging_dirname()
    assert copy.unbuilt == built.unbuilt


# MatchSecondaryFiles.select ---------------------------------------------------------


def _select(
    tmp_path: Path,
    store: Path,
    relpaths: ty.Sequence[str],
    glob: str = "{PatientID}/*.dat",
    roots: bool = True,
) -> list[str]:
    inbox = tmp_path / "inbox"
    for relpath in relpaths:
        (inbox / relpath).parent.mkdir(parents=True, exist_ok=True)
        (inbox / relpath).write_text(relpath)
    skeletons = checked(ListMetadataSkeletons(store)).act()
    selected = checked(MatchSecondaryFiles(File, glob, ID_PATTERN)).select(
        [inbox / r for r in relpaths], [inbox] if roots else None, skeletons
    )
    return [p.relative_to(inbox).as_posix() for p in selected]


def test_select_relative_glob(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", PatientID="P01")
    _skeleton(store, "s2")  # can't fill the glob, so selects nothing
    relpaths = ["P01/602.LISTMODE.dat", "P01/notes.txt", "P99/603.LISTMODE.dat"]
    assert _select(tmp_path, store, relpaths) == ["P01/602.LISTMODE.dat"]


def test_select_absolute_glob(tmp_path: Path) -> None:
    store = tmp_path / "store"
    _skeleton(store, "s1", PatientID="P01")
    glob = str(tmp_path / "inbox") + "/{PatientID}/*.dat"
    relpaths = ["P01/602.LISTMODE.dat", "P02/603.LISTMODE.dat"]
    assert _select(tmp_path, store, relpaths, glob=glob) == ["P01/602.LISTMODE.dat"]


def test_select_default_roots_are_the_files_directories(tmp_path: Path) -> None:
    """Without source roots, a relative glob is resolved against each file's own
    directory, as ClaimInputFiles' layout is"""
    store = tmp_path / "store"
    _skeleton(store, "s1", PatientID="P01")
    relpaths = ["P01/602.LISTMODE.dat"]
    assert _select(tmp_path, store, relpaths, roots=False) == []
    assert _select(tmp_path, store, relpaths, glob="*.dat", roots=False) == relpaths


def test_select_without_skeletons_or_files(tmp_path: Path) -> None:
    store = tmp_path / "store"
    assert _select(tmp_path, store, ["P01/602.LISTMODE.dat"]) == []
    match = checked(MatchSecondaryFiles(File, "*.dat", ID_PATTERN))
    assert match.select([], None, []) == []
    with pytest.raises(RuntimeError, match="check_configuration"):
        MatchSecondaryFiles(File, "*.dat", ID_PATTERN).select([], None, [])
