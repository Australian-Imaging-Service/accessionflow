"""Writing skeletons into a metadata store and claiming secondary files, for the tests
of the secondary collate steps and entry (see ``prefect-migration-docs/ROADMAP.md``,
Phase 1d)"""

import json
import typing as ty
from pathlib import Path

from accessionflow.api.collate import ClaimedFiles, ClaimInputFiles
from accessionflow.helpers.run_uid import staged_name

RUN_UID = "20261202010000_aaaaaa"
# Gives each '<id>.<RESOURCE>.dat' file its acquisition ID and resource
ID_PATTERN = r".*/(?P<id>\d+)\.(?P<resource>[A-Z_]+)\.dat"


def labels_of(subject: str) -> dict[str, str]:
    return {"project": "P", "subject": subject, "session": "V1"}


def write_skeleton(
    store: Path,
    subject: str,
    acquisitions: ty.Mapping[str, tuple[str, dict[str, ty.Any]]] | None = None,
    **metadata: ty.Any,
) -> str:
    """Writes the skeleton of subject's accession into the store, as
    StoreMetadataSkeleton would, with the given metadata and acquisitions, each
    '<id>: (<type>, <metadata>)', and returns its name"""
    labels = labels_of(subject)
    name = staged_name(labels)
    skeleton_dir = store / name
    skeleton_dir.mkdir(parents=True)
    (skeleton_dir / "__METADATA__.json").write_text(
        json.dumps({"__labels__": labels, "__uid__": f"uid-{subject}", **metadata})
    )
    for acquisition_id, (acquisition_type, acquisition_metadata) in (
        acquisitions or {}
    ).items():
        acquisition_dir = skeleton_dir / f"{acquisition_id}.{acquisition_type}"
        acquisition_dir.mkdir()
        (acquisition_dir / "__METADATA__.json").write_text(
            json.dumps(acquisition_metadata)
        )
    return name


def write_inbox(tmp_path: Path, *relpaths: str, inbox_name: str = "inbox") -> Path:
    """Writes a file at each path in the inbox, holding its path, and returns the
    inbox"""
    inbox = tmp_path / inbox_name
    inbox.mkdir(parents=True, exist_ok=True)
    for relpath in relpaths:
        path = inbox / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relpath)
    return inbox


def claim_files(
    tmp_path: Path, *relpaths: str, inbox_name: str = "inbox"
) -> ClaimedFiles:
    """Writes the files in an inbox and claims them, as a run would"""
    inbox = write_inbox(tmp_path, *relpaths, inbox_name=inbox_name)
    files = [inbox / relpath for relpath in relpaths]
    return ClaimInputFiles(tmp_path / "proc", tmp_path / "error").act(
        files, RUN_UID, [inbox]
    )
