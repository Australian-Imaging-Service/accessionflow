"""Tests of the steps that match a run's secondary files to the skeletons in the
metadata store (see ``prefect-migration-docs/ROADMAP.md``, Phase 1d, S1)"""

import json
import logging
import pickle
import typing as ty
from pathlib import Path

import pytest
from fileformats.generic import File

from accessionflow.api.collate import (
    ClaimedFiles,
    ClaimInputFiles,
    ListMetadataSkeletons,
    MatchedFile,
    MatchSecondaryFiles,
    SecondaryMatches,
)
from accessionflow.api.tests.collate.collect import checked
from accessionflow.helpers.run_uid import staged_name

RUN_UID = "20261202010000_aaaaaa"
ID_PATTERN = r".*/(?P<id>\d+)\.(?P<resource>[A-Z_]+)\.dat"


def _labels(subject: str) -> dict[str, str]:
    return {"project": "P", "subject": subject, "session": "V1"}


def _skeleton(store: Path, subject: str, **metadata: ty.Any) -> str:
    """Writes the skeleton of subject's accession into the store, as
    StoreMetadataSkeleton would, and returns its name"""
    labels = _labels(subject)
    name = staged_name(labels)
    skeleton_dir = store / name
    skeleton_dir.mkdir(parents=True)
    (skeleton_dir / "__METADATA__.json").write_text(
        json.dumps({"__labels__": labels, "__uid__": f"uid-{subject}", **metadata})
    )
    return name


def _claim(tmp_path: Path, *relpaths: str, inbox_name: str = "inbox") -> ClaimedFiles:
    inbox = tmp_path / inbox_name
    files = []
    for relpath in relpaths:
        path = inbox / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relpath)
        files.append(path)
    return ClaimInputFiles(tmp_path / "proc", tmp_path / "error").act(
        files, RUN_UID, [inbox]
    )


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
) -> dict[str, list[tuple[str, str, str, str]]]:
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
            ("P01/602.COUNTRATE.dat", "602", "602", "COUNTRATE"),
            ("P01/602.LISTMODE.dat", "602", "602", "LISTMODE"),
        ],
        s2: [("P02/603.LISTMODE.dat", "603", "603", "LISTMODE")],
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
        s1: [("P01/602.LISTMODE.dat", "602", "602", "LISTMODE")]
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
        s1: [("A/603.LISTMODE.dat", "603", "603", "LISTMODE")]
    }


def test_match_identity_pattern_not_matching(tmp_path: Path) -> None:
    store = tmp_path / "store"
    s1 = _skeleton(store, "s1", PatientID="P01")
    claimed = _claim(tmp_path, "P01/602.LISTMODE.dat", "P01/notes.dat")
    matches = _match(claimed, store)
    assert _summary(matches, claimed) == {
        s1: [("P01/602.LISTMODE.dat", "602", "602", "LISTMODE")]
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
        s1: [("P01/raw/day1/602.LISTMODE.dat", "602", "602", "LISTMODE")]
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
