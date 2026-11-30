"""Accessions are labelled with a project, subject and session, whatever store they are
going to (see ``prefect-migration-docs/ROADMAP.md``, Phase 1, Store-neutral labels,
N4). Accessions labelled with other levels by an earlier version still load"""

import json
from pathlib import Path

import pytest
from fileformats.core import FileSet
from fileformats.generic import File

from accessionflow.exceptions import AccessionParseError
from accessionflow.helpers.metadata import Metadata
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
    assert accession.name == accession.staging_dirname() == "PROJ.P01.V2"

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


def _saved_by_an_earlier_version(
    tmp_path: Path, labels: dict[str, str], run_uid: str | None = None
) -> Path:
    """An accession labelled with other levels, as an earlier 'label folder --level'
    did, and recorded for a store, as earlier versions did"""
    accession = _accession(tmp_path)
    accession.labels = labels  # not through label(), which now refuses other levels
    accession.run_uid = run_uid
    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    metadata_fpath = saved_dir / Metadata.FNAME
    metadata = json.loads(metadata_fpath.read_text())
    metadata["__store_type__"] = "folder"
    metadata_fpath.write_text(json.dumps(metadata))
    return saved_dir


def test_accession_with_other_levels_still_loads(tmp_path: Path) -> None:
    """Its saved labels are read as they are, and its '__store_type__' is ignored"""
    labels = {"site": "SYD", "cohort": "A", "subject": "P01", "visit": "V2"}
    saved_dir = _saved_by_an_earlier_version(tmp_path, labels)
    assert saved_dir.name == "SYD.A.P01.V2"
    reloaded = Accession.load(saved_dir)
    assert list(reloaded.labels.items()) == list(labels.items())
    assert not hasattr(reloaded, "store_type")


@pytest.mark.parametrize(
    "suffix, dirname",
    [
        # a primary label (as the combiner gives) is joined with '_'
        ("abc123", "a.b.c.d_abc123"),
        # any other suffix is joined with '.', as before
        ("abc_123", "a.b.c.d.abc_123"),
        # a run UID is joined with '_'
        ("20261125073856_a3f09c", "a.b.c.d_20261125073856_a3f09c"),
    ],
)
def test_suffix_follows_any_number_of_saved_levels(
    tmp_path: Path, suffix: str, dirname: str
) -> None:
    labels = {"l1": "a", "l2": "b", "l3": "c", "l4": "d"}
    saved_dir = _saved_by_an_earlier_version(tmp_path, labels, run_uid=suffix)
    assert saved_dir.name == dirname
    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == labels
    assert reloaded.run_uid == suffix


def test_primary_label_with_underscore_in_labels(tmp_path: Path) -> None:
    """A combined accession's name, <labels>_<primary_label>, parses back from the
    saved labels, even when a label contains '_' itself"""
    accession = _accession(tmp_path, A="p", B="s_2", C="S1_scan")
    accession.label({"project": "A", "subject": "B", "session": "C"})
    accession.run_uid = "combined"
    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    assert saved_dir.name == "p.s_2.S1_scan_combined"
    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == {"project": "p", "subject": "s_2", "session": "S1_scan"}
    assert reloaded.run_uid == "combined"


def test_run_uid_with_underscores_and_hyphens_in_labels(tmp_path: Path) -> None:
    accession = _accession(tmp_path, A="p-1", B="s_2", C="S1_scan")
    accession.label({"project": "A", "subject": "B", "session": "C"})
    accession.run_uid = "20261125073856_a3f09c"
    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    assert saved_dir.name == "p-1.s_2.S1_scan_20261125073856_a3f09c"
    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == {"project": "p-1", "subject": "s_2", "session": "S1_scan"}
    assert reloaded.run_uid == "20261125073856_a3f09c"


def test_legacy_staging_dir_is_read_as_project_subject_session(tmp_path: Path) -> None:
    """Accessions staged before the labels' level names were saved"""
    accession = _accession(tmp_path, StudyID="PROJ", PatientID="SUBJ", Acc="SESS")
    accession.label({"project": "StudyID", "subject": "PatientID", "session": "Acc"})
    _, saved_dir = accession.save(tmp_path / "out", copy_mode=FileSet.CopyMode.copy)
    metadata_fpath = saved_dir / Metadata.FNAME
    metadata = json.loads(metadata_fpath.read_text())
    del metadata[Accession.LABELS_METADATA_KEY]
    metadata_fpath.write_text(json.dumps(metadata))

    reloaded = Accession.load(saved_dir)
    assert reloaded.labels == {"project": "PROJ", "subject": "SUBJ", "session": "SESS"}


def test_staging_dir_with_wrong_number_of_labels_is_refused(tmp_path: Path) -> None:
    saved_dir = _saved_by_an_earlier_version(tmp_path, {"l1": "a", "l2": "b"})
    renamed = saved_dir.rename(saved_dir.parent / "a.b.c.d")
    with pytest.raises(AccessionParseError, match="labels"):
        Accession.load(renamed)
