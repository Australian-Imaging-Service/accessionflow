"""The secondary combine API entry: combines the secondary accession runs of each session
that has had no new one for a quiet period into one secondary accession, and removes
the session's copy in the metadata store (see ``prefect-migration-docs/ROADMAP.md``,
Phase 1d, S3). A secondary collate run, e.g. the folder source's
`collate_secondary_accession_run`, delivers the secondary accession runs"""

import typing as ty
from datetime import datetime, timedelta
from pathlib import Path

from fileformats.core import FileSet

from accessionflow.api.collate import RemoveMetadataSkeleton, combine_quiet_groups
from accessionflow.helpers.arg_types import ClashSpec, OnResourceClash

__all__ = ["combine_secondary_accession_runs"]


def combine_secondary_accession_runs(
    runs_dir: Path,
    output_dir: Path,
    error_dir: Path,
    metadata_store: Path,
    quiet_period: timedelta,
    secondary_label: str,
    *,
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error",
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy,
    now: datetime | None = None,
    raise_errors: bool = False,
) -> list[str]:
    """Combines the secondary accession runs of each session that has had no new one
    for the quiet period into one secondary accession, ``<name>_<secondary_label>``, in
    the output directory, beside the session's primary accession, and removes the
    session's copy in the metadata store, ``<metadata_store>/<name>``, which is no
    longer needed (see ``prefect-migration-docs/ROADMAP.md``, Phase 1d, S3)

    1. Makes each step with its configuration, and checks every step's configuration
       (`Step.check_configuration`), e.g. the secondary label, the quiet period and the
       metadata store, before anything is changed.
    2. Lists the secondary accession runs, grouped by their labels
       (`ListAccessionRuns`), and selects the quiet groups (`SelectQuietGroups`). If
       none is quiet, nothing is created.
    3. Reserves the combine run's UID by creating its build directory,
       ``<output_dir>/__build__/<run_uid>/`` (`ReserveBuildDir`).
    4. For each quiet group: `CombineAccessionRuns`, `DeliverCombined`,
       `RemoveMetadataSkeleton` and `remove_accession_runs`. A group that fails has its
       accession runs moved to ``<error_dir>/<name>_<run_uid>/``
       (`CombineAccessionRuns.clean_up`), even if its combined accession was delivered
       before the copy couldn't be removed, which is then left in the store.
    5. Removes the build directories, in the output directory and in the metadata
       store, however the run ends (`ReserveBuildDir.clean_up` and
       `RemoveMetadataSkeleton.clean_up`).

    These are the steps of `combine_quiet_groups`, with `RemoveMetadataSkeleton` after
    each delivery. Secondary files of a session that arrive after its copy was removed
    are selected by no skeleton, so they stay in the input, as the secondary collate
    run doesn't claim them. A group whose ``<name>_<secondary_label>`` is still in the
    output directory, e.g. after the session's primary accession was combined again, is
    an error, as in `combine_primary_accession_runs`: its accession runs are moved to
    the error directory, and the delivered accession is untouched.

    Errors are returned rather than logged: the caller summarises them.

    Parameters
    ----------
    runs_dir : Path
        the secondary accession-runs directory, which the secondary collate delivers to
    output_dir : Path
        the directory the combined secondary accessions are delivered to
    error_dir : Path
        the directory the accession runs of a group that fails are moved to
    metadata_store : Path
        the directory the copies of the primary accessions' metadata are kept in
    quiet_period : timedelta
        how long a group must have had no new accession run before it is combined
    secondary_label : str
        the suffix of the combined secondary accessions' names, e.g. 'secondary'
    on_resource_clash : OnResourceClash | Sequence[ClashSpec], optional
        what to do when two accession runs have a different resource in the same
        acquisition under the same name, by default "error"
    copy_mode : FileSet.CopyMode, optional
        how the files are saved, by default hard-linked if possible, otherwise copied
    now : datetime, optional
        the current time, by default now, for tests
    raise_errors : bool, optional
        whether a group that fails raises, after its accession runs are moved to the
        error directory, instead of being skipped

    Returns
    -------
    list[str]
        the error message of each group that wasn't combined. Empty if all were

    Raises
    ------
    ValueError
        if ``secondary_label``, ``quiet_period`` or ``metadata_store`` is invalid.
        Nothing has been changed
    """
    return combine_quiet_groups(
        runs_dir,
        output_dir,
        error_dir,
        quiet_period,
        secondary_label,
        RemoveMetadataSkeleton(metadata_store),
        on_resource_clash=on_resource_clash,
        copy_mode=copy_mode,
        now=now,
        raise_errors=raise_errors,
    )
