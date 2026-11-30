"""Accessions are labelled with a project, subject and session, whatever store they are
going to (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels,
N4), and named by a hash of them (N5)"""

import json
from pathlib import Path

import pytest
from fileformats.core import FileSet
from fileformats.generic import File

from accessionflow.exceptions import AccessionParseError
from accessionflow.helpers.metadata import Metadata
from accessionflow.helpers.run_uid import staged_name
from accessionflow.model.accession import Accession
from accessionflow.model.acquisition import Acquisition
from accessionflow.model.resource import Resource

LABEL_FIELDS = {"project": "StudyID", "subject": "PatientID", "session": "Visit"}


def _accession(tmp_path: Path, **metadata: str) -> Accession:
    seed = tmp_path / "data.txt"
    seed.write_text("data")
    accession = Accession(
        uid="1.2.3",
        acquisitions=[
            Acquisition("1", "t1", resources={"RAW": Resource("RAW", File(seed))})
        ],
    )
    for key, value in metadata.items():
        accession.metadata[key] = value
    return accession


def test_label(tmp_path: Path) -> None:
    accession = _accession(tmp_path, StudyID="PROJ", PatientID="P01", Visit="V2")
    # Given in any order, the labels are in the levels' order
    fields = {"session": "Visit", "project": "StudyID", "subject": "PatientID"}
    assert accession.label(fields) == {}
    assert list(accession.labels.items()) == [
        ("project", "PROJ"),
        ("subject", "P01"),
        ("session", "V2"),
    ]
    # Named by a hash of the labels, which holds none of them
    name = staged_name({"project": "PROJ", "subject": "P01", "session": "V2"})
    assert accession.name == accession.staging_dirname() == accession.path == name
    assert not any(label in name for label in ("PROJ", "P01", "V2"))

    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    saved = json.loads((saved_dir / Metadata.FNAME).read_text())
    assert saved[Accession.LABELS_METADATA_KEY] == accession.labels
    assert "__store_type__" not in saved
    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == accession.labels
    assert reloaded.run_uid is None


@pytest.mark.parametrize(
    "label_fields",
    [
        {"site": "SiteID", "subject": "PatientID"},
        {"project": "StudyID", "subject": "PatientID"},
        {**LABEL_FIELDS, "visit": "Visit"},
    ],
)
def test_label_refuses_other_levels(
    tmp_path: Path, label_fields: dict[str, str]
) -> None:
    accession = _accession(tmp_path, StudyID="PROJ", PatientID="P01", Visit="V2")
    with pytest.raises(ValueError, match="labelled with"):
        accession.label(label_fields)
    assert accession.labels == {}


def test_resolve_labels_of_any_levels(tmp_path: Path) -> None:
    """A store's own levels, e.g. those of the deprecated 'label folder --level', are
    resolved without being assigned"""
    accession = _accession(tmp_path, SiteID="SYD", Cohort="A", PatientID="P01")
    levels = accession.resolve_labels(
        {"site": "SiteID", "cohort": "Cohort", "subject": "PatientID", "run": "Run"},
        constant_labels={"run": "R1"},
    )
    assert list(levels.items()) == [
        ("site", "SYD"),
        ("cohort", "A"),
        ("subject", "P01"),
        ("run", "R1"),
    ]
    assert accession.labels == {}


def test_resolve_labels_missing_field(tmp_path: Path) -> None:
    accession = _accession(tmp_path, PatientID="P01")
    missing: dict[str, str] = {}
    levels = accession.resolve_labels(
        {"site": "SiteID", "subject": "PatientID"}, missing_ids=missing
    )
    assert set(missing) == {"SiteID"}
    assert levels["site"].startswith("INVALID_MISSING_")
    # Without missing_ids, a missing field raises
    with pytest.raises(AccessionParseError):
        accession.resolve_labels({"site": "SiteID"})


def test_constant_labels(tmp_path: Path) -> None:
    accession = _accession(tmp_path, PatientID="P01", Visit="V1")
    accession.label(LABEL_FIELDS, constant_labels={"project": "PROJ"})
    assert accession.labels == {"project": "PROJ", "subject": "P01", "session": "V1"}
    with pytest.raises(ValueError, match="not label levels"):
        accession.resolve_labels(
            {"subject": "PatientID"}, constant_labels={"site": "S"}
        )


def test_unresolved_label_is_invalid(tmp_path: Path) -> None:
    accession = _accession(tmp_path, PatientID="P01", Visit="V1")
    missing = accession.label(LABEL_FIELDS)
    assert set(missing) == {"StudyID"}
    assert accession.labels["project"].startswith("INVALID_MISSING_")
    assert accession.invalid_ids


def test_describe_acquisitions(tmp_path: Path) -> None:
    accession = _accession(tmp_path)
    accession.acquisitions["1"].metadata["SeriesDescription"] = "T1w"
    accession.describe_acquisitions("SeriesDescription")
    assert accession.acquisitions["1"].type == "T1w"
    accession.describe_acquisitions("Missing")  # keeps the description it has
    assert accession.acquisitions["1"].type == "T1w"


def _saved(tmp_path: Path, run_uid: str | None = None) -> Path:
    accession = _accession(tmp_path, A="p-1", B="s_2", C="S1_scan")
    accession.label({"project": "A", "subject": "B", "session": "C"})
    accession.run_uid = run_uid
    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    return saved_dir


SAVED_LABELS = {"project": "p-1", "subject": "s_2", "session": "S1_scan"}


@pytest.mark.parametrize(
    "suffix", [None, "combined", "20261125073856_a3f09c", "v2-final"]
)
def test_suffix_parses_back(tmp_path: Path, suffix: str | None) -> None:
    """A run UID, or a combined accession's primary label, is joined with '_', and
    parses back whatever the labels hold, as the name holds no '_'"""
    saved_dir = _saved(tmp_path, run_uid=suffix)
    name = staged_name(SAVED_LABELS)
    assert saved_dir.name == (f"{name}_{suffix}" if suffix else name)
    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == SAVED_LABELS
    assert reloaded.run_uid == suffix


def test_load_needs_the_saved_labels(tmp_path: Path) -> None:
    saved_dir = _saved(tmp_path)
    metadata_fpath = saved_dir / Metadata.FNAME
    metadata = json.loads(metadata_fpath.read_text())
    del metadata[Accession.LABELS_METADATA_KEY]
    metadata_fpath.write_text(json.dumps(metadata))
    with pytest.raises(AccessionParseError, match="no labels saved"):
        Accession.load(saved_dir)


@pytest.mark.parametrize(
    "dirname",
    [
        "p-1.s_2.S1_scan",  # named by the labels, as before
        "0123456789abcdef",  # another accession's name
        "anything",
    ],
)
def test_load_refuses_a_dir_not_named_by_its_labels(
    tmp_path: Path, dirname: str
) -> None:
    saved_dir = _saved(tmp_path)
    renamed = saved_dir.rename(saved_dir.parent / dirname)
    with pytest.raises(AccessionParseError, match="isn't named by its labels"):
        Accession.load(renamed)
