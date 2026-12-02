"""Tests of the helpers that match secondary files to an accession (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S1)"""

import pytest

from accessionflow.helpers.attached_files import (
    check_identity_pattern,
    fill_glob,
    identify_attached,
)


def test_fill_glob() -> None:
    metadata = {"PatientID": "P 01", "StudyDate": "20261202"}
    assert fill_glob("{PatientID}/{StudyDate}*.ptd", metadata, False) == (
        "P 01/20261202*.ptd"
    )
    assert fill_glob("{PatientID}/*.ptd", metadata, True) == "P_01/*.ptd"


def test_fill_glob_missing_field_raises() -> None:
    with pytest.raises(KeyError):
        fill_glob("{PatientName}/*.ptd", {"PatientID": "P01"}, False)


def test_identify_attached() -> None:
    pattern = check_identity_pattern(
        r".*/(?P<id>\d+)\.(?P<type>[A-Z]+)\.(?P<resource>\w+)\.dat"
    )
    assert identify_attached("/in/P01/602.PET.LISTMODE.dat", pattern) == (
        "602",
        "PET",
        "LISTMODE",
    )


def test_identify_attached_type_defaults_to_the_id() -> None:
    pattern = check_identity_pattern(r".*/(?P<id>\d+)\.(?P<resource>\w+)\.dat")
    assert identify_attached("/in/602.LISTMODE.dat", pattern) == (
        "602",
        "602",
        "LISTMODE",
    )


def test_identify_attached_no_match_raises() -> None:
    pattern = check_identity_pattern(r".*/(?P<id>\d+)\.(?P<resource>\w+)\.dat")
    with pytest.raises(ValueError, match="did not match file path /in/notes.txt"):
        identify_attached("/in/notes.txt", pattern)


@pytest.mark.parametrize(
    "pattern, match",
    [
        (r"(?P<id>\d+", "isn't a valid regular expression"),
        (r"(?P<id>\d+)\.dat", "no named group 'resource'"),
        (r".*\.dat", "no named group 'id' or 'resource'"),
    ],
)
def test_check_identity_pattern_refuses(pattern: str, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        check_identity_pattern(pattern)
