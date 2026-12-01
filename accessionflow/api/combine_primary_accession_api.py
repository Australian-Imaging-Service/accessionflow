"""The combine API entry: combines the accession runs of each session that has had no
new one for a quiet period into one accession (see
``prefect-migration-docs/ROADMAP.md``, Phase 1b). A collate run, e.g. the folder
source's `collate_primary_accession_run`, delivers the accession runs"""

import typing as ty
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path

from fileformats.core import FileSet

from accessionflow.api.collate import (
    AccessionRunGroup,
    CombineAccessionRuns,
    DeliverCombined,
    ListAccessionRuns,
    ReserveBuildDir,
    SelectQuietGroups,
    StoreMetadataSkeleton,
    remove_accession_runs,
)
from accessionflow.api.staging import for_each_accession
from accessionflow.helpers.arg_types import ClashSpec, OnResourceClash

__all__ = ["combine_primary_accession_runs"]


def combine_primary_accession_runs(
    runs_dir: Path,
    output_dir: Path,
    error_dir: Path,
    metadata_store: Path,
    quiet_period: timedelta,
    primary_label: str,
    *,
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error",
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy,
    now: datetime | None = None,
    raise_errors: bool = False,
) -> list[str]:
    """Combines the accession runs of each session that has had no new accession run
    for the quiet period into one accession, ``<name>_<primary_label>``, in the
    output directory, and keeps a metadata-only copy of each in the metadata store,
    ``<metadata_store>/<name>`` (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1,
    Combine, and Phase 1c, P3, and ``prefect-migration-docs/ROADMAP.md``, Phase 1b)

    1. Makes each step with its configuration, and checks every step's configuration
       (`Step.check_configuration`), e.g. the primary label, the quiet period and the
       metadata store, before anything is changed.
    2. Lists the accession runs, grouped by their labels (`ListAccessionRuns`), and
       selects the quiet groups (`SelectQuietGroups`). If none is quiet, nothing is
       created.
    3. Reserves the combine run's UID by creating its build directory,
       ``<output_dir>/__build__/<run_uid>/`` (`ReserveBuildDir`).
    4. For each quiet group: `CombineAccessionRuns`, `DeliverCombined`,
       `StoreMetadataSkeleton` and `remove_accession_runs`. A group that fails has its
       accession runs moved to ``<error_dir>/<name>_<run_uid>/``
       (`CombineAccessionRuns.clean_up`), even if its combined accession was delivered
       before the metadata couldn't be stored.
    5. Removes the build directories, in the output directory and in the metadata
       store, however the run ends (`ReserveBuildDir.clean_up` and
       `StoreMetadataSkeleton.clean_up`).

    Errors are returned rather than logged: the caller summarises them.

    Parameters
    ----------
    runs_dir : Path
        the accession-runs directory, which collate delivers to
    output_dir : Path
        the directory the combined accessions are delivered to
    error_dir : Path
        the directory the accession runs of a group that fails are moved to
    metadata_store : Path
        the directory a metadata-only copy of each combined accession is kept in,
        ``<name>``, replacing an earlier copy of the same session
    quiet_period : timedelta
        how long a group must have had no new accession run before it is combined
    primary_label : str
        the suffix of the combined accessions' names, e.g. 'combined'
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
        if ``primary_label``, ``quiet_period`` or ``metadata_store`` is invalid.
        Nothing has been changed
    """
    list_runs = ListAccessionRuns(runs_dir)
    select = SelectQuietGroups(quiet_period)
    reserve = ReserveBuildDir(output_dir)
    combine = CombineAccessionRuns(error_dir, on_resource_clash)
    deliver = DeliverCombined(output_dir, primary_label, copy_mode)
    store = StoreMetadataSkeleton(metadata_store)
    # Every step's configuration is checked before anything is changed
    for step in (list_runs, select, reserve, combine, deliver, store):
        step.check_configuration()
    groups = select.act(list_runs.act(), now)
    if not groups:
        return []
    with ExitStack() as stack:
        run_uid, build_dir = reserve.act()
        reserve.register_clean_up(stack, build_dir)
        store.register_clean_up(stack, run_uid)

        def combine_group(group: AccessionRunGroup) -> Path:
            with ExitStack() as group_stack:
                # Before it acts, so a group that fails in any step is moved
                combine.register_clean_up(group_stack, group, run_uid)
                accession = combine.act(group)
                delivered = deliver.act(accession, group, build_dir)
                store.act(delivered, run_uid)
                remove_accession_runs(group)
            return delivered

        failures = for_each_accession(
            groups,
            combine_group,
            "Combining accession runs",
            raise_errors=raise_errors,
            name_of=lambda group: group.name,
        )
    return [message for _, message in failures]
