"""Making staged accession directories in tests, named by the hash of their labels
(see ``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels, N5)"""

import json
import typing as ty
from pathlib import Path

from accessionflow.helpers.metadata import Metadata
from accessionflow.helpers.run_uid import staged_name
from accessionflow.model.accession import Accession

LABELS = {"project": "proj", "subject": "subj", "session": "sess"}


def staged_dirname(
    labels: ty.Mapping[str, str] = LABELS, suffix: str | None = None
) -> str:
    """The directory name of a staged accession with these labels, and suffix"""
    name = staged_name(labels)
    return f"{name}_{suffix}" if suffix else name


def make_staged_dir(
    parent: Path,
    labels: ty.Mapping[str, str] = LABELS,
    suffix: str | None = None,
    metadata: ty.Mapping[str, ty.Any] | None = None,
) -> Path:
    """Creates an (empty) staged accession directory, named by the hash of its labels,
    with the labels saved in its metadata, as a listing reads them

    Parameters
    ----------
    parent : Path
        the staging directory
    labels : Mapping[str, str], optional
        its project, subject and session labels
    suffix : str, optional
        a run UID or primary label
    metadata : Mapping[str, Any], optional
        more metadata to save with the labels

    Returns
    -------
    Path
        the directory
    """
    session_dir = Path(parent) / staged_dirname(labels, suffix)
    session_dir.mkdir(parents=True, exist_ok=True)
    saved = {Accession.LABELS_METADATA_KEY: dict(labels), **dict(metadata or {})}
    (session_dir / Metadata.FNAME).write_text(json.dumps(saved))
    return session_dir
