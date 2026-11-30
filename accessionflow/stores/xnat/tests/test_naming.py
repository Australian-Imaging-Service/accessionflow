"""The naming step of the XNAT store (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1,
Store-neutral labels, N2)"""

import json
from pathlib import Path

import pytest

from accessionflow.helpers.metadata import Metadata
from accessionflow.helpers.run_uid import is_staged_name
from accessionflow.model.accession import Accession
from accessionflow.model.tests.staged import staged_dirname
from accessionflow.stores.xnat.naming import XnatIds, xnat_ids
from accessionflow.stores.xnat.remotes import XnatLocalSessionListing


def test_xnat_ids() -> None:
    labels = {"project": "PROJ", "subject": "P01", "session": "V1"}
    assert xnat_ids(labels, "PROJ.P01.V1_combined") == XnatIds("PROJ", "P01", "V1")


@pytest.mark.parametrize(
    "labels",
    [
        {"site": "SYD", "subject": "P01", "visit": "V1"},  # a folder store's levels
        {"project": "PROJ", "subject": "P01"},  # a level missing
        {"project": "PROJ", "subject": "P01", "session": "V1", "site": "SYD"},
    ],
)
def test_xnat_ids_refuses_other_levels(labels: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="not XNAT's project, subject and session"):
        xnat_ids(labels, "an-accession")


def test_listing_ids_come_from_the_saved_labels(tmp_path: Path) -> None:
    """The labels saved in the metadata name the session on XNAT, not its directory
    name"""
    session_dir = tmp_path / "anything_combined"
    session_dir.mkdir()
    labels = {"project": "PROJ", "subject": "P01", "session": "V1"}
    (session_dir / Metadata.FNAME).write_text(
        json.dumps({Accession.LABELS_METADATA_KEY: labels})
    )
    listing = XnatLocalSessionListing(session_dir)
    assert listing.xnat_ids == XnatIds("PROJ", "P01", "V1")
    assert (listing.project_id, listing.subject_id, listing.session_id) == (
        "PROJ",
        "P01",
        "V1",
    )


def test_listing_of_a_folder_labelled_session_is_refused(tmp_path: Path) -> None:
    session_dir = tmp_path / "SYD.P01_combined"
    session_dir.mkdir()
    (session_dir / Metadata.FNAME).write_text(
        json.dumps({Accession.LABELS_METADATA_KEY: {"site": "SYD", "subject": "P01"}})
    )
    with pytest.raises(ValueError, match="not XNAT's project"):
        XnatLocalSessionListing(session_dir).project_id


@pytest.mark.parametrize(
    "dirname, session_only",
    [
        (staged_dirname(), False),
        (staged_dirname(suffix="combined"), False),
        ("MR-SESSION-1", True),  # an existing XNAT session's label
        ("proj.subj.sess", True),  # no longer an accession's name
    ],
)
def test_upload_tells_accessions_from_session_only_dirs(
    tmp_path: Path, dirname: str, session_only: bool
) -> None:
    """By the shape of the name: an accession is named by the hash of its labels"""
    assert is_staged_name(dirname) is not session_only
