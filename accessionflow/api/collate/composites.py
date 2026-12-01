"""Sequences of the collate steps, which the CLI runs and the flows repository mirrors
(see ``prefect-migration-docs/CHANGELOG.md``, Phase 1, Composites)"""

import typing as ty
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path

import attrs
from fileformats.core import FileSet
from fileformats.core.exceptions import FormatMismatchError

from accessionflow.api.staging import (
    for_each_accession,
    prepare_build_dir,
    remove_build_dir,
    run_build_dir,
)
from accessionflow.api.step import Step
from accessionflow.helpers.arg_types import (
    ClashSpec,
    IDSpec,
    MetadataTable,
    OnResourceClash,
    PathMetadataPattern,
    PathMetadataRegex,
)
from accessionflow.model.accession import Accession

from .assign import assign_labels
from .claim import ClaimedFiles
from .classify import (
    check_datatypes,
    classify_paths,
    disable_metadata_reading,
    drop_ignored_filesets,
    expand_claimed_paths,
    plan_recursion,
)
from .combine import (
    AccessionRunGroup,
    CombineAccessionRuns,
    DeliverCombined,
    ListAccessionRuns,
    ReserveBuildDir,
    SelectQuietGroups,
    remove_accession_runs,
)
from .group import group_into_accessions
from .metadata import (
    apply_constant_fields,
    apply_path_metadata,
    inject_accession_tables,
    inject_fileset_tables,
    load_metadata_tables,
    merge_path_metadata,
    tag_fileset_types,
)
from .save import move_to_target, warn_if_hardlinks_unavailable

__all__ = [
    "ApplyFilesetMetadata",
    "BuildAccessions",
    "BuildFilesets",
    "ClassifiedFilesets",
    "MoveAccessions",
    "combine_accession_runs",
]


@attrs.frozen
class ClassifiedFilesets:
    """What `BuildFilesets` returns

    Attributes
    ----------
    filesets : list[FileSet]
        the file-sets of the wanted datatypes, for `ApplyFilesetMetadata`
    ignored : list[FileSet]
        the file-sets of ignored datatypes, which `drop_ignored_filesets` dropped. Pass
        them to `FinishClaim`, which records their files as ignored
    """

    filesets: list[FileSet] = attrs.field(converter=list)
    ignored: list[FileSet] = attrs.field(converter=list)


@attrs.define
class BuildFilesets(Step):
    """Turns the claimed files into file-sets. No metadata is read or applied

    `check_configuration` checks the datatypes (`check_datatypes`) and that they can be
    used with ``recursive`` (`plan_recursion`), so a bad configuration fails before the
    claim. `act` makes the recursion plan again, which is cheap, and runs
    `expand_claimed_paths`, `classify_paths` and `drop_ignored_filesets`.

    Parameters
    ----------
    datatypes : Sequence[type[FileSet]]
        the datatypes to collate
    ignore_datatypes : Sequence[type[FileSet]], optional
        the datatypes expected but not wanted, whose file-sets are dropped as ignored
    recursive : bool, optional
        whether to classify the files in the claimed directories one by one
    allow_unrecognised : Sequence[str], optional
        patterns of the base names that no datatype needs to recognise
    """

    datatypes: ty.Sequence[type[FileSet]]
    ignore_datatypes: ty.Sequence[type[FileSet]] = ()
    recursive: bool = False
    allow_unrecognised: ty.Sequence[str] = ()

    def _check_configuration(self) -> None:
        check_datatypes(self.datatypes, self.ignore_datatypes)
        # Only as a check: it raises for datatypes that can't be used with recursive
        plan_recursion(self.datatypes, self.ignore_datatypes, self.recursive)

    def act(self, claimed: ClaimedFiles) -> ClassifiedFilesets:
        """Classifies the claimed files

        Parameters
        ----------
        claimed : ClaimedFiles
            the run's claim, from `ClaimInputFiles`

        Returns
        -------
        ClassifiedFilesets
            the file-sets to collate, and the ignored file-sets for `FinishClaim`

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        FormatMismatchError
            if a claimed file isn't recognised. A note lists the unrecognised files'
            original paths, and the run directory that holds them
        """
        self._require_checked()
        recursion = plan_recursion(
            self.datatypes, self.ignore_datatypes, self.recursive
        )
        fspaths = expand_claimed_paths(claimed, self.datatypes, recursion)
        try:
            classified = classify_paths(
                fspaths,
                self.datatypes,
                recursion.ignore_datatypes,
                self.allow_unrecognised,
            )
        except FormatMismatchError as e:
            _note_original_paths(e, fspaths, claimed)
            raise
        filesets = drop_ignored_filesets(
            classified, self.datatypes, recursion.ignore_datatypes
        )
        kept_ids = {id(f) for f in filesets}
        ignored = [f for f in classified if id(f) not in kept_ids]
        return ClassifiedFilesets(filesets=filesets, ignored=ignored)


@attrs.define
class ApplyFilesetMetadata(Step):
    """Adds the file-sets' metadata

    `check_configuration`:
       * merges the glob-like path patterns into the regexes
       * reads the metadata tables
       * checks that no constant field is a column of a table that `BuildAccessions`
         injects later (accession, acquisition or resource), which would override it

    `act` adds the metadata from the paths, the datatype tag and the file-set tables,
    then the constant fields, so the constants override any of them.

    Parameters
    ----------
    dont_read_metadata : Sequence[type[FileSet]], optional
        the datatypes whose files aren't read for metadata
    path_metadata : Sequence[PathMetadataPattern], optional
        glob-like patterns that read metadata fields from the paths
    path_metadata_regex : Sequence[PathMetadataRegex], optional
        regexes that read metadata fields from the paths, applied after the patterns
    metadata_tables : Sequence[MetadataTable], optional
        the metadata tables, whose file-set rows are joined. Pass the same objects to
        `BuildAccessions`: each table is read once and kept in its object
    constant_fields : Mapping[str, str], optional
        metadata fields set to the same value on every file-set, e.g. the labels given
        as constants, from `constant_label_fields`
    """

    dont_read_metadata: ty.Sequence[type[FileSet]] = ()
    path_metadata: ty.Sequence[PathMetadataPattern] = ()
    path_metadata_regex: ty.Sequence[PathMetadataRegex] = ()
    metadata_tables: ty.Sequence[MetadataTable] = ()
    constant_fields: ty.Mapping[str, str] = attrs.field(factory=dict)
    _regexes: list[PathMetadataRegex] = attrs.field(
        factory=list, init=False, repr=False
    )
    _tables: list[MetadataTable] = attrs.field(factory=list, init=False, repr=False)

    def _check_configuration(self) -> None:
        self._regexes = merge_path_metadata(
            self.path_metadata, self.path_metadata_regex
        )
        self._tables = load_metadata_tables(self.metadata_tables)
        for table in self._tables:
            if table.row_frequency not in ("accession", "acquisition", "resource"):
                continue
            if clashes := sorted(set(self.constant_fields) & set(table.table)):
                raise ValueError(
                    f"The constant fields {clashes} are also columns of the "
                    f"{table.row_frequency} metadata table {table.table_file}, which "
                    "would override them"
                )

    def act(
        self, filesets: ty.Sequence[FileSet], claimed: ClaimedFiles
    ) -> list[FileSet]:
        """Adds the metadata. The file-sets are changed in place, and returned

        Parameters
        ----------
        filesets : the file-sets, from `BuildFilesets`
        claimed : the run's claim, whose original paths the path metadata is read from

        Returns
        -------
        the same file-sets, with their metadata, for `BuildAccessions`

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        filesets = disable_metadata_reading(filesets, self.dont_read_metadata)
        filesets = apply_path_metadata(filesets, self._regexes, claimed)
        filesets = tag_fileset_types(filesets)
        filesets = inject_fileset_tables(filesets, self._tables)
        return apply_constant_fields(filesets, self.constant_fields)


@attrs.define
class BuildAccessions(Step):
    """Groups the file-sets into accessions: steps 14 and 15

    `check_configuration` reads the metadata tables (`load_metadata_tables`). `act`
    runs `group_into_accessions`, then `inject_accession_tables`.

    Parameters
    ----------
    accession_uid_field : Sequence[IDSpec]
        how each file-set's accession is identified
    acquisition_id_field : Sequence[IDSpec], optional
        how each file-set's acquisition is identified
    resource_field : Sequence[IDSpec], optional
        how each file-set's resource is labelled
    on_resource_clash : OnResourceClash | Sequence[ClashSpec], optional
        what to do when two file-sets have the same acquisition and resource
    metadata_tables : Sequence[MetadataTable], optional
        the metadata tables, whose accession, acquisition and resource rows are joined.
        Pass the same objects as to `ApplyFilesetMetadata`
    """

    accession_uid_field: ty.Sequence[IDSpec]
    acquisition_id_field: ty.Sequence[IDSpec] = ()
    resource_field: ty.Sequence[IDSpec] = ()
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error"
    metadata_tables: ty.Sequence[MetadataTable] = ()
    _tables: list[MetadataTable] = attrs.field(factory=list, init=False, repr=False)

    def _check_configuration(self) -> None:
        self._tables = load_metadata_tables(self.metadata_tables)

    def act(
        self, filesets: ty.Sequence[FileSet], run_uid: str | None = None
    ) -> list[Accession]:
        """Groups the file-sets

        Parameters
        ----------
        filesets : Sequence[FileSet]
            the file-sets with their metadata, from `ApplyFilesetMetadata`
        run_uid : str, optional
            the run's UID, given to the accessions

        Returns
        -------
        list[Accession]
            the accessions, for `MoveAccessions`

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        accessions = group_into_accessions(
            filesets,
            self.accession_uid_field,
            self.acquisition_id_field,
            self.resource_field,
            self.on_resource_clash,
            run_uid,
        )
        return inject_accession_tables(accessions, self._tables)


@attrs.define
class MoveAccessions(Step):
    """Labels the accessions and moves them to the target directory: steps 16 to 18

    `check_configuration` checks that there are label levels. The labels are made from
    each accession's metadata only, so its directory name matches the metadata saved
    with it: labels given as constants are written to the metadata by
    `ApplyFilesetMetadata` (`constant_label_fields`). `act` runs `warn_if_hardlinks_unavailable` once,
    then, for each accession in turn, `assign_labels` followed by `move_to_target`
    (with `for_each_accession`). An accession that fails, e.g. with
    `LabelsNotAssignedError` or an error saving it, is skipped and its files stay in the
    run directory. Pass the failures to `FinishClaim` as ``failed``, so that their files
    are recorded as failed in the unprocessed directory.

    Each accession is built in the run's build directory,
    ``<output_dir>/__build__/<run_uid>/`` (`run_build_dir`), which `act` creates, and is
    then renamed into place, so the target directory never holds a part-built one.
    `clean_up` removes the build directory.

    Parameters
    ----------
    output_dir : Path
        the target directory the accessions are moved into
    label_fields : Mapping[str, str]
        the metadata field each label is made from, keyed by level (see
        `assign_labels`)
    acquisition_field : str, optional
        the metadata field each acquisition's description is made from
    copy_mode : FileSet.CopyMode, optional
        how the files are saved, by default hard-linked if possible, otherwise copied
    collation_map : dict[type[FileSet], FileSet.CopyCollation], optional
        the collation used to save each datatype
    conversion_map : dict[type[FileSet], tuple[type[FileSet], dict[str, str]]], optional
        the datatypes converted as they are saved, to a datatype and its options
    raise_errors : bool, optional
        whether to raise the first failure instead of skipping the accession. The
        accessions before it have already been delivered
    """

    output_dir: Path = attrs.field(converter=Path)
    label_fields: ty.Mapping[str, str]
    acquisition_field: str | None = None
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy
    collation_map: dict[type[FileSet], FileSet.CopyCollation] | None = None
    conversion_map: dict[type[FileSet], tuple[type[FileSet], dict[str, str]]] | None = (
        None
    )
    raise_errors: bool = False

    def _check_configuration(self) -> None:
        if not self.label_fields:
            raise ValueError("No label levels were given to label the accessions with")

    def act(
        self,
        accessions: ty.Sequence[Accession],
        run_uid: str,
        claimed: ClaimedFiles,
    ) -> list[tuple[Accession, str]]:
        """Labels and delivers the accessions

        Parameters
        ----------
        accessions : Sequence[Accession]
            the accessions to deliver, from `BuildAccessions`
        run_uid : str
            the run's UID, which names its build directory and the accessions'
            directories
        claimed : ClaimedFiles
            the run's claim, from `ClaimInputFiles`

        Returns
        -------
        list[tuple[Accession, str]]
            each accession that failed, with its error message (traceback included), in
            order. Empty if all were delivered

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        # A retry of the run reuses the build directory of its first attempt
        build_dir = prepare_build_dir(self.output_dir, run_uid)
        warn_if_hardlinks_unavailable(
            accessions, build_dir, self.copy_mode, self.conversion_map
        )

        def deliver(accession: Accession) -> Path:
            assign_labels(
                accession,
                self.label_fields,
                acquisition_field=self.acquisition_field,
            )
            return move_to_target(
                accession,
                build_dir,
                self.output_dir,
                claimed,
                copy_mode=self.copy_mode,
                collation_map=self.collation_map,
                conversion_map=self.conversion_map,
            )

        return for_each_accession(
            accessions, deliver, "Delivering accessions", raise_errors=self.raise_errors
        )

    def clean_up(self, run_uid: str, error: BaseException | None = None) -> None:
        """Removes the run's build directory, however the run ended, unless it still
        holds files, e.g. from a save that failed part way (`remove_build_dir`)

        Parameters
        ----------
        run_uid : str
            the run's UID, as given to `act`
        error : BaseException, optional
            the error the run raised, which doesn't change what is removed
        """
        remove_build_dir(run_build_dir(self.output_dir, run_uid))


def combine_accession_runs(
    runs_dir: Path,
    output_dir: Path,
    error_dir: Path,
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
    output directory (see ``prefect-migration-docs/CHANGELOG.md``, Phase 1, Combine)

    1. Makes each step with its configuration, and checks every step's configuration
       (`Step.check_configuration`), e.g. the primary label and the quiet period,
       before anything is changed.
    2. Lists the accession runs, grouped by their labels (`ListAccessionRuns`), and
       selects the quiet groups (`SelectQuietGroups`). If none is quiet, nothing is
       created.
    3. Reserves the combine run's UID by creating its build directory,
       ``<output_dir>/__build__/<run_uid>/`` (`ReserveBuildDir`).
    4. For each quiet group: `CombineAccessionRuns`, `DeliverCombined` and
       `remove_accession_runs`. A group that fails has its accession runs moved to
       ``<error_dir>/<name>_<run_uid>/`` (`CombineAccessionRuns.clean_up`).
    5. Removes the build directory, however the run ends (`ReserveBuildDir.clean_up`).

    Errors are returned rather than logged: the caller summarises them.

    Parameters
    ----------
    runs_dir : Path
        the accession-runs directory, which collate delivers to
    output_dir : Path
        the directory the combined accessions are delivered to
    error_dir : Path
        the directory the accession runs of a group that fails are moved to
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
        if ``primary_label`` or ``quiet_period`` is invalid. Nothing has been changed
    """
    list_runs = ListAccessionRuns(runs_dir)
    select = SelectQuietGroups(quiet_period)
    reserve = ReserveBuildDir(output_dir)
    combine = CombineAccessionRuns(error_dir, on_resource_clash)
    deliver = DeliverCombined(output_dir, primary_label, copy_mode)
    # Every step's configuration is checked before anything is changed
    for step in (list_runs, select, reserve, combine, deliver):
        step.check_configuration()
    groups = select.act(list_runs.act(), now)
    if not groups:
        return []
    with ExitStack() as stack:
        run_uid, build_dir = reserve.act()
        reserve.register_clean_up(stack, build_dir)

        def combine_group(group: AccessionRunGroup) -> Path:
            with ExitStack() as group_stack:
                # Before it acts, so a group that fails in any step is moved
                combine.register_clean_up(group_stack, group, run_uid)
                accession = combine.act(group)
                delivered = deliver.act(accession, group, build_dir)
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


def _note_original_paths(
    error: FormatMismatchError, fspaths: ty.Sequence[ty.Any], claimed: ClaimedFiles
) -> None:
    """Adds a note naming the original paths of the claimed paths the error lists, one
    per line of its message"""
    lines = set(str(error).splitlines())
    unrecognised = [p for p in fspaths if str(p) in lines]
    if not unrecognised:
        return
    originals = "\n".join(str(claimed.original_of(p)) for p in unrecognised)
    error.add_note(
        f"The unrecognised files were claimed from:\n{originals}\n"
        f"The run's files are in '{claimed.run_dir}'"
    )
