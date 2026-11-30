"""The naming step of the XNAT store: the IDs a staged accession has on XNAT (see
``prefect-migration-docs/CHANGELOG.md``, Phase 1, Store-neutral labels, N2)

Collate labels every accession with a project, subject and session, whatever store it
is going to. XNAT uses them as its project, subject and session IDs. The IDs are made
from the labels, never from the accession's staged directory name, which N5 makes a
hash of the labels.
"""

import typing as ty

import attrs

__all__ = ["XNAT_LEVELS", "XnatIds", "xnat_ids"]

# The levels of the labels XNAT names an accession with
XNAT_LEVELS = ("project", "subject", "session")


@attrs.frozen
class XnatIds:
    """The IDs of an accession on XNAT"""

    project: str
    subject: str
    session: str


def xnat_ids(labels: ty.Mapping[str, str], name: str) -> XnatIds:
    """The IDs of a staged accession on XNAT, from its labels. Both 'upload' and
    'check-upload' name an accession with it, first, so the two always agree

    Parameters
    ----------
    labels : Mapping[str, str]
        the accession's labels, keyed by level
    name : str
        the accession's staged name, for the error message

    Returns
    -------
    XnatIds
        its project, subject and session IDs

    Raises
    ------
    ValueError
        if the levels of the labels aren't project, subject and session, e.g. an
        accession labelled by 'label folder --level ...'
    """
    if set(labels) != set(XNAT_LEVELS):
        raise ValueError(
            f"'{name}' is labelled with the levels {list(labels)}, not XNAT's project, "
            "subject and session. Label it with 'label xnat' to store it in XNAT"
        )
    return XnatIds(
        project=labels["project"], subject=labels["subject"], session=labels["session"]
    )
