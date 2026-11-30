import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from accessionflow.helpers.remotes import LocalSessionListing
from accessionflow.helpers.run_uid import (
    PRIMARY_LABEL_RE,
    is_staged_name,
    run_uid_time,
    split_run_uid,
    split_staged_name,
    staged_name,
)
from accessionflow.model.tests.staged import make_staged_dir

NEW_UID = "20261125073856_a3f09c"
# The run UID Accession.from_paths made (a hash, then the time), no longer recognised
OLD_UID = "abc12320261124010203"

LABELS = {"project": "proj", "subject": "subj-01", "session": "S1_scan"}
NAME = staged_name(LABELS)


def test_staged_name_is_a_hash_of_the_labels() -> None:
    expected = hashlib.sha256(b"proj.subj-01.S1_scan").hexdigest()[:16]
    assert NAME == expected
    # The same labels in any order give the same name, and it holds none of them
    reordered = {"session": "S1_scan", "project": "proj", "subject": "subj-01"}
    assert staged_name(reordered) == NAME
    assert not any(label in NAME for label in LABELS.values())
    assert staged_name({**LABELS, "session": "S2"}) != NAME


@pytest.mark.parametrize(
    "labels",
    [{"site": "SYD", "subject": "P01"}, {"project": "P", "subject": "S"}],
)
def test_staged_name_refuses_other_levels(labels: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="named by its"):
        staged_name(labels)


@pytest.mark.parametrize(
    "dirname, expected",
    [
        (NAME, (NAME, None)),
        (f"{NAME}_combined", (NAME, "combined")),
        (f"{NAME}_{NEW_UID}", (NAME, NEW_UID)),
    ],
)
def test_split_staged_name(dirname: str, expected: tuple[str, str | None]) -> None:
    assert is_staged_name(dirname)
    assert split_staged_name(dirname) == expected


@pytest.mark.parametrize(
    "dirname",
    ["proj.subj.sess", f"proj.subj.sess_{NEW_UID}", "MR-SESSION-1", NAME[:15], ""],
)
def test_not_a_staged_name(dirname: str) -> None:
    assert not is_staged_name(dirname)
    with pytest.raises(ValueError, match="isn't the name of a staged accession"):
        split_staged_name(dirname)


@pytest.mark.parametrize(
    "name, expected",
    [
        (f"{NAME}_{NEW_UID}", (NAME, NEW_UID)),
        (NAME, (NAME, None)),
        (f"{NAME}_combined", (f"{NAME}_combined", None)),
        (f"{NAME}_20261125073856", (f"{NAME}_20261125073856", None)),
        # from_paths' run UID is no longer recognised
        (f"{NAME}_{OLD_UID}", (f"{NAME}_{OLD_UID}", None)),
    ],
)
def test_split_run_uid(name: str, expected: tuple[str, str | None]) -> None:
    assert split_run_uid(name) == expected


def test_session_listing_labels_are_the_saved_ones(tmp_path: Path) -> None:
    session_dir = make_staged_dir(tmp_path, LABELS, suffix="combined")
    assert LocalSessionListing(session_dir).labels == LABELS


def test_session_listing_without_saved_labels(tmp_path: Path) -> None:
    session_dir = tmp_path / NAME
    session_dir.mkdir()
    with pytest.raises(ValueError, match="no labels saved"):
        LocalSessionListing(session_dir).labels


def test_run_uid_time() -> None:
    expected = datetime(2026, 11, 25, 7, 38, 56, tzinfo=UTC)
    assert run_uid_time(NEW_UID) == expected
    for not_a_run_uid in ("combined", OLD_UID):
        with pytest.raises(ValueError, match="isn't a run UID"):
            run_uid_time(not_a_run_uid)


@pytest.mark.parametrize("label", ["combined", "v2", "Combined-1", "abc123"])
def test_primary_label_re_accepts(label: str) -> None:
    assert PRIMARY_LABEL_RE.fullmatch(label)


@pytest.mark.parametrize("label", ["", "a.b", "a_b", "-a", "a/b", "a b"])
def test_primary_label_re_refuses(label: str) -> None:
    assert not PRIMARY_LABEL_RE.fullmatch(label)
