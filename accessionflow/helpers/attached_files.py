"""Matching secondary files, which can't be labelled on their own, to an accession, as
``attach`` does and the secondary collate steps do (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S1)

A glob template, filled in from the accession's metadata, selects the files, and an
identity pattern, a regular expression with the named groups ``id``, ``resource`` and
optionally ``type`` matched against each file's path, gives the acquisition and the
resource it belongs to.
"""

import re
import typing as ty

__all__ = ["check_identity_pattern", "fill_glob", "identify_attached"]

# The named groups an identity pattern must have
IDENTITY_GROUPS = ("id", "resource")


def check_identity_pattern(pattern: str) -> re.Pattern[str]:
    """Compiles an identity pattern, checking that it has the groups it needs

    Parameters
    ----------
    pattern : str
        the regular expression, with the named groups ``id`` (the acquisition ID) and
        ``resource`` (the resource name), and optionally ``type`` (the acquisition type)

    Returns
    -------
    re.Pattern[str]
        the compiled pattern

    Raises
    ------
    ValueError
        if it isn't a valid regular expression, or lacks the ``id`` or ``resource``
        group
    """
    try:
        compiled = re.compile(pattern)
    except re.error as e:
        raise ValueError(
            f"Identity pattern '{pattern}' isn't a valid regular expression: {e}"
        ) from e
    missing = [g for g in IDENTITY_GROUPS if g not in compiled.groupindex]
    if missing:
        raise ValueError(
            f"Identity pattern '{pattern}' has no named group "
            + " or ".join(f"'{g}'" for g in missing)
            + " (e.g. '(?P<id>...)')"
        )
    return compiled


def fill_glob(
    template: str, metadata: ty.Mapping[str, ty.Any], spaces_to_underscores: bool
) -> str:
    """Fills in a glob template's ``{field}`` placeholders from an accession's metadata

    Parameters
    ----------
    template : str
        the glob template, e.g. ``'{PatientID}/*.ptd'``
    metadata : Mapping[str, Any]
        the accession's metadata
    spaces_to_underscores : bool
        whether spaces in the filled-in glob are replaced with underscores

    Returns
    -------
    str
        the glob

    Raises
    ------
    KeyError, IndexError, AttributeError or ValueError
        if a placeholder can't be filled in from the metadata
    """
    filled = template.format(**metadata)
    if spaces_to_underscores:
        filled = filled.replace(" ", "_")
    return filled


def identify_attached(path: str, pattern: re.Pattern[str]) -> tuple[str, str, str]:
    """Works out the acquisition and resource a file belongs to from its path

    Parameters
    ----------
    path : str
        the file's path
    pattern : re.Pattern[str]
        the identity pattern (`check_identity_pattern`), matched from the start of the
        path

    Returns
    -------
    tuple[str, str, str]
        the acquisition's ID, its type (the ID, if the pattern has no ``type`` group)
        and the resource's name

    Raises
    ------
    ValueError
        if the pattern doesn't match the path
    """
    match = pattern.match(path)
    if not match:
        raise ValueError(
            f"Regular expression '{pattern.pattern}' did not match file path {path}"
        )
    acquisition_id = match.group("id")
    try:
        acquisition_type = match.group("type")
    except IndexError:
        acquisition_type = acquisition_id
    return acquisition_id, acquisition_type, match.group("resource")
