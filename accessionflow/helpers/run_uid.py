"""The names of staged accessions, and the run UIDs they can end with (see
``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels, N5)

A labelled accession's directory is named ``<name>[_<suffix>]``. The name is a hash of
its project, subject and session labels (`staged_name`), so it holds no personal health
information, and the accessions of one session share it. The suffix is a run UID for an
accession delivered by a collate run, e.g. ``3f9a0c1d2e4b5a67_20261125073856_a3f09c``,
or a primary label for one written by the combiner, e.g. ``3f9a0c1d2e4b5a67_combined``.
The hash holds no ``_``, so the suffix is everything after the first ``_``. The labels
themselves are saved in the accession's metadata.
"""

import hashlib
import re
import typing as ty
from datetime import UTC, datetime

__all__ = [
    "PRIMARY_LABEL_RE",
    "RUN_UID_RE",
    "RUN_UID_SEPARATOR",
    "STAGED_LEVELS",
    "STAGED_NAME_LENGTH",
    "STAGED_NAME_RE",
    "is_staged_name",
    "run_uid_time",
    "split_run_uid",
    "split_staged_name",
    "staged_name",
]

# A run UID made by make_run_uid (the UTC time, '_' and 6 random hex characters)
RUN_UID_RE = re.compile(r"\d{14}_[0-9a-f]{6}")

# Joins the name and the suffix (a run UID or a primary label) in a labelled
# accession's directory name
RUN_UID_SEPARATOR = "_"

# A primary label, which names a combined accession in place of a run UID. It has no
# '_' (which joins the suffix to a staged accession's name)
PRIMARY_LABEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")

_RUN_UID_TIME = re.compile(r"(?P<time>\d{14})_[0-9a-f]{6}")

_TRAILING_RUN_UID = re.compile(
    rf"(?P<base>.+){RUN_UID_SEPARATOR}(?P<run_uid>{RUN_UID_RE.pattern})\Z"
)


# The levels a staged accession is labelled with, which its name is a hash of
STAGED_LEVELS = ("project", "subject", "session")

# The number of hex characters of the SHA-256 that name a staged accession: 64 bits, so
# a collision is negligible at any realistic number of sessions
STAGED_NAME_LENGTH = 16

# A staged accession's directory name: its hash, optionally followed by '_<suffix>'
STAGED_NAME_RE = re.compile(
    rf"(?P<name>[0-9a-f]{{{STAGED_NAME_LENGTH}}})"
    rf"(?:{RUN_UID_SEPARATOR}(?P<suffix>.+))?"
)


def staged_name(labels: ty.Mapping[str, str]) -> str:
    """The name of a staged accession: the first `STAGED_NAME_LENGTH` hex characters of
    the SHA-256 of its labels, '<project>.<subject>.<session>', in UTF-8. The same
    labels always give the same name, and the name holds none of them

    Parameters
    ----------
    labels : Mapping[str, str]
        the accession's project, subject and session labels

    Returns
    -------
    str
        the name

    Raises
    ------
    ValueError
        if the levels aren't project, subject and session
    """
    if set(labels) != set(STAGED_LEVELS):
        raise ValueError(
            f"A staged accession is named by its {list(STAGED_LEVELS)} labels, not "
            f"{list(labels)}"
        )
    joined = ".".join(labels[level] for level in STAGED_LEVELS)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:STAGED_NAME_LENGTH]


def is_staged_name(name: str) -> bool:
    """Whether a directory name is a staged accession's, '<hash>[_<suffix>]'"""
    return STAGED_NAME_RE.fullmatch(name) is not None


def split_staged_name(name: str) -> tuple[str, str | None]:
    """Splits the suffix, a run UID or a primary label, off a staged accession's
    directory name

    Parameters
    ----------
    name : str
        the directory name, e.g. ``3f9a0c1d2e4b5a67_combined``

    Returns
    -------
    tuple[str, str | None]
        the name's hash, and the suffix, or None if it has none

    Raises
    ------
    ValueError
        if it isn't a staged accession's name
    """
    match = STAGED_NAME_RE.fullmatch(name)
    if match is None:
        raise ValueError(f"'{name}' isn't the name of a staged accession")
    return match["name"], match["suffix"]


def split_run_uid(name: str) -> tuple[str, str | None]:
    """Splits a trailing ``_<run_uid>`` off a directory name

    Parameters
    ----------
    name : str
        the directory name, e.g. ``proj.subj.sess_20261125073856_a3f09c``

    Returns
    -------
    tuple[str, str | None]
        the name without the run UID, and the run UID, or the name unchanged and None
        if it doesn't end with one
    """
    if match := _TRAILING_RUN_UID.fullmatch(name):
        return match["base"], match["run_uid"]
    return name, None


def run_uid_time(run_uid: str) -> datetime:
    """The time a run UID was made, in UTC

    Parameters
    ----------
    run_uid : str
        a run UID, ``YYYYMMDDHHMMSS_<6 hex>`` (`make_run_uid`)

    Returns
    -------
    datetime
        the time, with the UTC time zone

    Raises
    ------
    ValueError
        if ``run_uid`` isn't a run UID
    """
    match = _RUN_UID_TIME.fullmatch(run_uid)
    if match is None:
        raise ValueError(f"'{run_uid}' isn't a run UID")
    return datetime.strptime(match["time"], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
