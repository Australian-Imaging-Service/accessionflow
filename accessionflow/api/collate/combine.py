"""Combining the accession runs of a session into one accession, once no new accession
run has arrived for it for a quiet period (see ``prefect-migration-docs/CHANGELOG.md``,
Phase 1, Combine)

Each collate run delivers an accession run per project.subject.session it found files
for, named ``<name>_<run_uid>`` (the name is a hash of its labels), into an
accession-runs directory. The combiner groups them by their labels, and once a group's
newest accession run is older than the quiet period, it combines the group into one
accession, ``<name>_<primary_label>``, in the output directory, and removes the
accession runs.
"""

import json
import shutil
import typing as ty
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path

import attrs
from fileformats.core import FileSet

from accessionflow.api.staging import (
    BUILD_NAME_DEFAULT,
    for_each_accession,
    remove_build_dir,
)
from accessionflow.api.step import Step
from accessionflow.helpers.arg_types import ClashSpec, OnResourceClash
from accessionflow.helpers.logging import logger
from accessionflow.helpers.metadata import Metadata, _values_equal
from accessionflow.helpers.run_uid import (
    PRIMARY_LABEL_RE,
    RUN_UID_RE,
    run_uid_time,
    split_staged_name,
)
from accessionflow.model.accession import Accession

from .claim import reserve_run_uid, write_error_record

__all__ = [
    "COMBINED_FROM_KEY",
    "METADATA_STORE_NAME_DEFAULT",
    "RUNS_NAME_DEFAULT",
    "SECONDARY_RUNS_NAME_DEFAULT",
    "AccessionRunGroup",
    "CombineAccessionRuns",
    "DeliverCombined",
    "ListAccessionRuns",
    "RemoveMetadataSkeleton",
    "ReserveBuildDir",
    "SelectQuietGroups",
    "StoreMetadataSkeleton",
    "check_metadata_store",
    "check_primary_label",
    "combine_quiet_groups",
    "remove_accession_runs",
]

# The metadata key a combined accession records the names of its accession runs under
COMBINED_FROM_KEY = "__combined_from__"

# The subdirectory of the output directory that the CLI delivers the accession runs to
# by default, for the combiner. Later stages don't see it, because list_session_dirs
# skips directories whose names start with '__'
RUNS_NAME_DEFAULT = "__runs__"

# The subdirectory of the output directory that the CLI keeps the metadata store in by
# default (`StoreMetadataSkeleton`), skipped by the later stages for the same reason
METADATA_STORE_NAME_DEFAULT = "__metadata_store__"

# The subdirectory of the output directory that the CLI delivers the secondary accession
# runs to by default (Phase 1d), skipped by the later stages for the same reason
SECONDARY_RUNS_NAME_DEFAULT = "__secondary_runs__"


@attrs.frozen
class AccessionRunGroup:
    """The accession runs of one project.subject.session, as listed by
    `ListAccessionRuns`. The unit a flow maps the combine over

    Attributes
    ----------
    name : str
        their staged name, a hash of their labels (`staged_name`), e.g.
        ``3f9a0c1d2e4b5a67``
    run_dirs : tuple[Path, ...]
        the accession runs' directories, oldest first
    newest : datetime
        the time of the newest accession run's run UID, in UTC
    """

    name: str
    run_dirs: tuple[Path, ...] = attrs.field(converter=tuple)
    newest: datetime


def check_primary_label(primary_label: str) -> None:
    """Checks the primary label that names the combined accessions,
    ``<name>_<primary_label>``

    Raises
    ------
    ValueError
        if it isn't letters, digits and '-' (starting with a letter or digit), so that
        it can't be confused with the labels, or if it is in the form of a run UID, so
        that a combined accession can't be taken for an accession run
    """
    if not PRIMARY_LABEL_RE.fullmatch(primary_label):
        raise ValueError(
            f"Primary label '{primary_label}' must be letters, digits and '-', "
            "starting with a letter or digit"
        )
    if RUN_UID_RE.fullmatch(primary_label):
        raise ValueError(
            f"Primary label '{primary_label}' can't be in the form of a run UID"
        )


@attrs.define
class ListAccessionRuns(Step):
    """Lists the accession runs in the accession-runs directory, grouped by their
    labels

    An accession run is a directory named ``<name>_<run_uid>``, where the name is a hash
    of its labels (`staged_name`). Hidden directories, directories whose names start
    with ``__`` (e.g. the build directories), and any other entries are skipped. Its
    configuration needs no checks.

    Parameters
    ----------
    runs_dir : Path
        the accession-runs directory, which collate delivers to
    """

    runs_dir: Path = attrs.field(converter=Path)

    def act(self) -> list[AccessionRunGroup]:
        """Lists the accession runs

        Returns
        -------
        list[AccessionRunGroup]
            a group per labels, sorted by name, each with its accession runs oldest
            first. Empty if the directory doesn't exist
        """
        runs_dir = self.runs_dir
        if not runs_dir.exists():
            return []
        by_name: dict[str, list[tuple[datetime, Path]]] = {}
        for entry in sorted(runs_dir.iterdir()):
            if entry.name.startswith((".", "__")) or not entry.is_dir():
                continue
            try:
                name, run_uid = split_staged_name(entry.name)
            except ValueError:
                run_uid = None
            if run_uid is None or not RUN_UID_RE.fullmatch(run_uid):
                logger.debug("Skipping '%s', which isn't an accession run", entry)
                continue
            by_name.setdefault(name, []).append((run_uid_time(run_uid), entry))
        groups = []
        for name, runs in sorted(by_name.items()):
            runs.sort()
            groups.append(
                AccessionRunGroup(
                    name=name, run_dirs=[p for _, p in runs], newest=runs[-1][0]
                )
            )
        return groups


@attrs.define
class SelectQuietGroups(Step):
    """Selects the groups that have had no new accession run for the quiet period

    The time of an accession run is the time in its run UID, when its collate run
    started, not a file's modification time, so it doesn't depend on the file system,
    and a retried delivery doesn't reset it.

    `check_configuration` refuses a negative quiet period.

    Parameters
    ----------
    quiet_period : timedelta
        how long a group must have had no new accession run
    """

    quiet_period: timedelta

    def _check_configuration(self) -> None:
        if self.quiet_period < timedelta(0):
            raise ValueError(
                f"The quiet period can't be negative ({self.quiet_period})"
            )

    def act(
        self, groups: ty.Sequence[AccessionRunGroup], now: datetime | None = None
    ) -> list[AccessionRunGroup]:
        """Selects the quiet groups

        Parameters
        ----------
        groups : Sequence[AccessionRunGroup]
            the groups, from `ListAccessionRuns`
        now : datetime, optional
            the current time, by default now. A naive time is taken as local time

        Returns
        -------
        list[AccessionRunGroup]
            the quiet groups, in the same order

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        now = datetime.now(UTC) if now is None else now.astimezone(UTC)
        cutoff = now - self.quiet_period
        return [g for g in groups if g.newest <= cutoff]


@attrs.define
class ReserveBuildDir(Step):
    """Reserves an unused UID for a combine run by creating its build directory,
    ``<output_dir>/__build__/<run_uid>/``, exclusively (`reserve_run_uid`). Its
    configuration needs no checks

    Parameters
    ----------
    output_dir : Path
        the directory the combined accessions are delivered to
    """

    output_dir: Path = attrs.field(converter=Path)

    def act(self) -> tuple[str, Path]:
        """Makes the combine run's UID and creates its build directory

        Returns
        -------
        tuple[str, Path]
            the run's UID, and its build directory

        Raises
        ------
        RuntimeError
            if every one of `RUN_UID_ATTEMPTS` UIDs is taken
        """
        return reserve_run_uid(self.output_dir / BUILD_NAME_DEFAULT)

    def clean_up(self, build_dir: Path, error: BaseException | None = None) -> None:
        """Removes the build directory, however the run ended, unless it still holds
        files, e.g. from a save that failed part way (`remove_build_dir`)

        Parameters
        ----------
        build_dir : Path
            the build directory, from `act`
        error : BaseException, optional
            the error the run raised, which doesn't change what is removed
        """
        remove_build_dir(build_dir)


@attrs.define
class CombineAccessionRuns(Step):
    """Combines a group's accession runs into one accession, in memory

    The combined accession starts from the oldest accession run's labels, UID and
    fields, and has no run UID. The resources of every accession run are added
    to it in turn, oldest first (`Accession.add_resource`), so a resource that is
    identical to one already added (the same checksums) is skipped, and any other clash
    is resolved by ``on_resource_clash``. The names of the accession runs are recorded
    in its metadata, under `COMBINED_FROM_KEY`.

    The metadata each level holds of its own (e.g. from a metadata table), rather than
    collated from the level below it, is carried over. A key that two accession runs
    give different values is an error, as are different fields.

    `clean_up` moves the accession runs of a group that failed to be combined,
    delivered, stored or removed to the error directory. Its configuration needs no checks.

    Parameters
    ----------
    error_dir : Path
        the directory the accession runs of a group that fails are moved to
    on_resource_clash : OnResourceClash | Sequence[ClashSpec], optional
        what to do when two accession runs have a different resource in the same
        acquisition under the same name, by default "error"
    """

    error_dir: Path = attrs.field(converter=Path)
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error"

    def act(self, group: AccessionRunGroup) -> Accession:
        """Combines the group's accession runs

        Parameters
        ----------
        group : AccessionRunGroup
            the group to combine, from `SelectQuietGroups`

        Returns
        -------
        Accession
            the combined accession, whose resources are still in the accession runs

        Raises
        ------
        ValueError
            if the accession runs' labels, own metadata or fields conflict, or a
            resource clash is an error under ``on_resource_clash``
        """
        accession_runs = [Accession.load(d) for d in group.run_dirs]
        for accession in accession_runs:
            _use_saved_metadata(accession)
        oldest = accession_runs[0]
        # The accession runs share a name, a hash of their labels, so different labels
        # would be a collision of the hash
        for run_dir, accession in zip(group.run_dirs, accession_runs):
            if accession.labels != oldest.labels:
                raise ValueError(
                    f"Accession runs '{group.run_dirs[0].name}' and '{run_dir.name}' share "
                    f"the name '{group.name}' but have different labels"
                )
        combined = oldest.new_empty()
        combined.run_uid = None
        # The metadata is gathered in plain dicts and set at the end: reading the combined
        # accession's metadata before its acquisitions are added would stop it collating
        # theirs (Metadata reads its collated values once)
        accession_metadata: dict[str, ty.Any] = {}
        acquisition_metadata: dict[str, dict[str, ty.Any]] = {}
        for run_dir, accession in zip(group.run_dirs, accession_runs):
            _merge_into(combined.fields, dict(accession.fields), "field", run_dir)
            _merge_into(
                accession_metadata,
                _own_metadata(accession.metadata, accession.acquisitions.values()),
                "metadata",
                run_dir,
            )
            for acquisition in accession.acquisitions.values():
                own = _own_metadata(
                    acquisition.metadata, acquisition.resources.values()
                )
                _merge_into(
                    acquisition_metadata.setdefault(acquisition.id, {}),
                    own,
                    f"metadata of acquisition '{acquisition.id}'",
                    run_dir,
                )
                for resource in acquisition.resources.values():
                    combined.add_resource(
                        acquisition.id,
                        acquisition.type,
                        resource.name,
                        resource.fileset,
                        attached=acquisition.attached,
                        on_clash=self.on_resource_clash,
                        metadata=dict(resource.metadata),
                    )
            for name, resource in accession.session_resources.items():
                existing = combined.session_resources.get(name)
                if existing is None:
                    combined.session_resources[name] = resource
                elif existing.checksums != resource.checksums:
                    raise ValueError(
                        f"Accession run '{run_dir.name}' has a different session resource "
                        f"'{name}' from an earlier accession run"
                    )
        for acquisition_id, own in acquisition_metadata.items():
            combined.acquisitions[acquisition_id].metadata.update(own)
        combined.metadata.update(accession_metadata)
        combined.metadata.update({COMBINED_FROM_KEY: [d.name for d in group.run_dirs]})
        return combined

    def clean_up(
        self,
        group: AccessionRunGroup,
        run_uid: str,
        error: BaseException | None = None,
    ) -> None:
        """Moves the accession runs of a group that couldn't be combined, delivered,
        stored or removed to ``<error_dir>/<name>_<run_uid>/``, with the error recorded in its
        ``error.json``

        It does nothing if the run didn't raise, if it was interrupted (e.g. Ctrl-C,
        which leaves the accession runs for the next combine), or if none of the
        group's accession runs is left

        Parameters
        ----------
        group : AccessionRunGroup
            the group
        run_uid : str
            the combine run's UID, which makes the directory's name unique
        error : BaseException, optional
            the error the group's combining raised
        """
        if not isinstance(error, Exception):
            return
        if not any(run_dir.exists() for run_dir in group.run_dirs):
            return
        _abandon_group(group, self.error_dir, error, run_uid)


def _use_saved_metadata(accession: Accession) -> None:
    """Stops the files of a loaded accession run being read for metadata, so that its
    resources' metadata is what collate saved. That already holds what was read from
    the files (``Metadata.save`` reads them first), unless their datatype was in
    ``dont_read_metadata``: reading them again would add the fields that it left out,
    and could replace saved values, e.g. from the paths, with the files' own"""
    resources = [
        resource
        for acquisition in accession.acquisitions.values()
        for resource in acquisition.resources.values()
    ] + list(accession.session_resources.values())
    for resource in resources:
        resource.fileset.metadata.read_disabled = True


@attrs.define
class DeliverCombined(Step):
    """Saves a combined accession into the build directory and moves it into the output
    directory, as ``<name>_<primary_label>``

    An accession that is already in the output directory under that name is never
    changed: it raises, so that the group is moved to the error directory, unless it is
    this group's combined accession, delivered by an earlier attempt that failed before
    `remove_accession_runs`. Then it is returned as it is, so a retry only removes the
    accession runs.

    `check_configuration` checks the primary label (`check_primary_label`).

    Parameters
    ----------
    output_dir : Path
        the directory the combined accessions are delivered to
    primary_label : str
        the suffix of the combined accessions' names, e.g. 'combined'
    copy_mode : FileSet.CopyMode, optional
        how the files are saved, by default hard-linked if possible, otherwise copied
    """

    output_dir: Path = attrs.field(converter=Path)
    primary_label: str
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy

    def _check_configuration(self) -> None:
        check_primary_label(self.primary_label)

    def act(
        self, accession: Accession, group: AccessionRunGroup, build_dir: Path
    ) -> Path:
        """Delivers the combined accession

        Parameters
        ----------
        accession : Accession
            the combined accession, from `CombineAccessionRuns`
        group : AccessionRunGroup
            the group it was combined from
        build_dir : Path
            the combine run's build directory, from `ReserveBuildDir`

        Returns
        -------
        Path
            the combined accession's directory in the output directory

        Raises
        ------
        FileExistsError
            if another accession is already in the output directory under the name
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        accession.run_uid = self.primary_label
        dest = self.output_dir / accession.staging_dirname()
        if dest.exists():
            if _combined_from(dest) == [d.name for d in group.run_dirs]:
                logger.info(
                    "'%s' was combined by an earlier attempt, keeping it", dest.name
                )
                return dest
            raise FileExistsError(
                f"'{dest}' is already in the output directory, so the accession runs of "
                f"'{group.name}' weren't combined"
            )
        _, saved_dir = accession.save(Path(build_dir), copy_mode=self.copy_mode)
        # A rename never replaces a directory with contents, so an accession delivered at
        # the same moment by another combiner isn't overwritten
        saved_dir.rename(dest)
        logger.info("Combined %s accession runs into '%s'", len(group.run_dirs), dest)
        return dest


def _to_path(value: Path | str | None) -> Path | None:
    return None if value is None else Path(value)


def check_metadata_store(metadata_store: Path | None) -> None:
    """Checks the metadata store a step is configured with

    Raises
    ------
    ValueError
        if it is missing (None), or exists but isn't a directory
    """
    if metadata_store is None or not str(metadata_store):
        raise ValueError("A metadata store is required")
    if metadata_store.exists() and not metadata_store.is_dir():
        raise ValueError(f"The metadata store '{metadata_store}' isn't a directory")


@attrs.define
class StoreMetadataSkeleton(Step):
    """Keeps a metadata-only copy of a delivered combined accession in the metadata
    store, as ``<metadata_store>/<name>``, where the name is the hash of its labels
    alone, so that it can be found by its labels, e.g. to attach secondary files to
    it later. The copy is the skeleton that ``Accession.unlink(keep_metadata=True)``
    leaves (`Accession.copy_metadata_skeleton`): the accession's and its
    acquisitions' metadata, but no resources.

    The skeleton is copied into ``<metadata_store>/__build__/<run_uid>/<name>``, in the
    store so that it is on the same file system, then renamed into place, so a reader
    never sees a partial copy. A copy that is already there, from an earlier combine of
    the same session, is replaced: it is renamed aside, the new one renamed in, then
    the old one removed, so ``<name>`` is missing for a moment, but never partial.

    `check_configuration` refuses a missing metadata store, or one that isn't a
    directory. `clean_up` removes the run's build directory in the store.

    Parameters
    ----------
    metadata_store : Path
        the directory the metadata-only copies are kept in, created if it doesn't exist
    """

    metadata_store: Path | None = attrs.field(converter=_to_path)

    def _check_configuration(self) -> None:
        check_metadata_store(self.metadata_store)

    def _build_dir(self, run_uid: str) -> Path:
        assert self.metadata_store is not None
        return _store_build_dir(self.metadata_store, run_uid)

    def act(self, delivered_dir: Path, run_uid: str) -> Path:
        """Stores the skeleton of a delivered combined accession

        Parameters
        ----------
        delivered_dir : Path
            the combined accession's directory in the output directory, from
            `DeliverCombined`
        run_uid : str
            the combine run's UID, from `ReserveBuildDir`, which names its build
            directory in the store

        Returns
        -------
        Path
            the copy's directory in the metadata store, ``<metadata_store>/<name>``

        Raises
        ------
        ValueError
            if the delivered directory isn't named as a staged accession
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        assert self.metadata_store is not None
        delivered_dir = Path(delivered_dir)
        name, _ = split_staged_name(delivered_dir.name)
        build_dir = self._build_dir(run_uid)
        build_dir.mkdir(parents=True, exist_ok=True)
        new = build_dir / name
        old = build_dir / f"{name}.old"
        for leftover in (new, old):
            # From an earlier attempt of this run
            if leftover.exists():
                shutil.rmtree(leftover)
        Accession.copy_metadata_skeleton(delivered_dir, new)
        dest = self.metadata_store / name
        replacing = dest.exists()
        if replacing:
            dest.rename(old)
        try:
            new.rename(dest)
        except BaseException:
            if replacing:
                old.rename(dest)
            raise
        if replacing:
            shutil.rmtree(old)
        logger.info("Stored the metadata of '%s' as '%s'", delivered_dir.name, dest)
        return dest

    def clean_up(self, run_uid: str, error: BaseException | None = None) -> None:
        """Removes the run's build directory in the metadata store,
        ``<metadata_store>/__build__/<run_uid>``, however the run ended. It holds
        only skeletons that weren't stored

        Parameters
        ----------
        run_uid : str
            the combine run's UID
        error : BaseException, optional
            the error the run raised, which doesn't change what is removed
        """
        if self.metadata_store is not None:
            _remove_store_build_dir(self.metadata_store, run_uid)


@attrs.define
class RemoveMetadataSkeleton(Step):
    """Removes a session's copy in the metadata store, ``<metadata_store>/<name>``,
    once its secondary accession has been combined and delivered, as the copy is no
    longer needed. Secondary files of the session that arrive later match nothing, and
    are left in the unprocessed directory (see ``prefect-migration-docs/ROADMAP.md``,
    Phase 1d, S3)

    The copy is renamed aside, into ``<metadata_store>/__build__/<run_uid>/``, and then
    deleted, so a reader never sees a half-removed copy. A session with no copy, e.g.
    after a retry, is left as it is.

    `check_configuration` refuses a missing metadata store, or one that isn't a
    directory (`check_metadata_store`). `clean_up` removes the run's build directory in
    the store.

    Parameters
    ----------
    metadata_store : Path
        the directory the metadata-only copies are kept in
    """

    metadata_store: Path | None = attrs.field(converter=_to_path)

    def _check_configuration(self) -> None:
        check_metadata_store(self.metadata_store)

    def act(self, delivered_dir: Path, run_uid: str) -> Path | None:
        """Removes the copy of a delivered combined accession's session

        Parameters
        ----------
        delivered_dir : Path
            the combined accession's directory in the output directory, from
            `DeliverCombined`
        run_uid : str
            the combine run's UID, from `ReserveBuildDir`, which names its build
            directory in the store

        Returns
        -------
        Path | None
            where the copy was, ``<metadata_store>/<name>``, or None if there was none

        Raises
        ------
        ValueError
            if the delivered directory isn't named as a staged accession
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        assert self.metadata_store is not None
        name, _ = split_staged_name(Path(delivered_dir).name)
        copy = self.metadata_store / name
        if not copy.exists():
            logger.debug("No copy of '%s' in the metadata store to remove", name)
            return None
        build_dir = _store_build_dir(self.metadata_store, run_uid)
        build_dir.mkdir(parents=True, exist_ok=True)
        aside = build_dir / f"{name}.removed"
        if aside.exists():  # from an earlier attempt of this run
            shutil.rmtree(aside)
        copy.rename(aside)
        shutil.rmtree(aside)
        logger.info("Removed the metadata of '%s' from '%s'", name, self.metadata_store)
        return copy

    def clean_up(self, run_uid: str, error: BaseException | None = None) -> None:
        """Removes the run's build directory in the metadata store,
        ``<metadata_store>/__build__/<run_uid>``, however the run ended

        Parameters
        ----------
        run_uid : str
            the combine run's UID
        error : BaseException, optional
            the error the run raised, which doesn't change what is removed
        """
        if self.metadata_store is not None:
            _remove_store_build_dir(self.metadata_store, run_uid)


def _store_build_dir(metadata_store: Path, run_uid: str) -> Path:
    """A combine run's build directory in the metadata store"""
    return metadata_store / BUILD_NAME_DEFAULT / run_uid


def _remove_store_build_dir(metadata_store: Path, run_uid: str) -> None:
    build_dir = _store_build_dir(metadata_store, run_uid)
    if build_dir.exists():
        shutil.rmtree(build_dir)


def combine_quiet_groups(
    runs_dir: Path,
    output_dir: Path,
    error_dir: Path,
    quiet_period: timedelta,
    label: str,
    after_delivery: "StoreMetadataSkeleton | RemoveMetadataSkeleton",
    *,
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error",
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy,
    now: datetime | None = None,
    raise_errors: bool = False,
) -> list[str]:
    """Combines the accession runs of each session that has had no new accession run
    for the quiet period into one accession, ``<name>_<label>``, in the output
    directory: the combine composite under `combine_primary_accession_runs` and
    `combine_secondary_accession_runs`, which differ in the step run after each
    delivery

    1. Makes each step with its configuration, and checks every step's configuration
       (`Step.check_configuration`), ``after_delivery``'s included, before anything is
       changed.
    2. Lists the accession runs, grouped by their labels (`ListAccessionRuns`), and
       selects the quiet groups (`SelectQuietGroups`). If none is quiet, nothing is
       created.
    3. Reserves the combine run's UID by creating its build directory,
       ``<output_dir>/__build__/<run_uid>/`` (`ReserveBuildDir`).
    4. For each quiet group: `CombineAccessionRuns`, `DeliverCombined`,
       ``after_delivery`` (e.g. `StoreMetadataSkeleton` or `RemoveMetadataSkeleton`)
       and `remove_accession_runs`. A group that fails has its accession runs moved to
       ``<error_dir>/<name>_<run_uid>/`` (`CombineAccessionRuns.clean_up`), even if its
       combined accession was delivered before ``after_delivery`` failed.
    5. Removes the build directories, however the run ends (`ReserveBuildDir.clean_up`
       and ``after_delivery.clean_up``).

    Parameters
    ----------
    runs_dir : Path
        the accession-runs directory
    output_dir : Path
        the directory the combined accessions are delivered to
    error_dir : Path
        the directory the accession runs of a group that fails are moved to
    quiet_period : timedelta
        how long a group must have had no new accession run before it is combined
    label : str
        the suffix of the combined accessions' names, e.g. 'combined'
    after_delivery : StoreMetadataSkeleton | RemoveMetadataSkeleton
        the step run with each delivered accession's directory and the run's UID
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
        if a step's configuration is invalid. Nothing has been changed
    """
    list_runs = ListAccessionRuns(runs_dir)
    select = SelectQuietGroups(quiet_period)
    reserve = ReserveBuildDir(output_dir)
    combine = CombineAccessionRuns(error_dir, on_resource_clash)
    deliver = DeliverCombined(output_dir, label, copy_mode)
    # Every step's configuration is checked before anything is changed
    for step in (list_runs, select, reserve, combine, deliver, after_delivery):
        step.check_configuration()
    groups = select.act(list_runs.act(), now)
    if not groups:
        return []
    with ExitStack() as stack:
        run_uid, build_dir = reserve.act()
        reserve.register_clean_up(stack, build_dir)
        after_delivery.register_clean_up(stack, run_uid)

        def combine_group(group: AccessionRunGroup) -> Path:
            with ExitStack() as group_stack:
                # Before it acts, so a group that fails in any step is moved
                combine.register_clean_up(group_stack, group, run_uid)
                accession = combine.act(group)
                delivered = deliver.act(accession, group, build_dir)
                after_delivery.act(delivered, run_uid)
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


def remove_accession_runs(group: AccessionRunGroup) -> None:
    """Deletes a group's accession runs, once their combined accession is delivered

    Parameters
    ----------
    group : AccessionRunGroup
        the group, from `SelectQuietGroups`
    """
    for run_dir in group.run_dirs:
        if run_dir.exists():
            shutil.rmtree(run_dir)


def _abandon_group(
    group: AccessionRunGroup,
    error_dir: Path,
    error: BaseException | str,
    run_uid: str,
) -> Path:
    """Moves the accession runs of a group that couldn't be combined to
    ``<error_dir>/<name>_<run_uid>/``, with the error recorded in its ``error.json``

    Parameters
    ----------
    group : AccessionRunGroup
        the group that failed
    error_dir : Path
        the directory the failed groups are moved to
    error : BaseException | str
        why it failed
    run_uid : str
        the combine run's UID, which makes the directory's name unique

    Returns
    -------
    Path
        the group's directory in the error directory
    """
    dest = Path(error_dir) / f"{group.name}_{run_uid}"
    dest.mkdir(parents=True)
    for run_dir in group.run_dirs:
        if run_dir.exists():
            shutil.move(run_dir, dest / run_dir.name)
    write_error_record(dest, error)
    logger.error("Moved the accession runs of '%s' to '%s'", group.name, dest)
    return dest


def _own_metadata(
    metadata: Metadata, children: ty.Iterable[ty.Any]
) -> dict[str, ty.Any]:
    """The metadata a level holds of its own, e.g. from a metadata table: the keys that
    aren't collated from the level below it, other than the bookkeeping keys"""
    collated = set().union(*(child.metadata.keys() for child in children))
    return {
        key: value
        for key, value in dict(metadata).items()
        if key not in collated
        and key not in Metadata.RESERVED_KEYS
        and key != COMBINED_FROM_KEY
    }


def _merge_into(
    target: ty.MutableMapping[str, ty.Any],
    values: ty.Mapping[str, ty.Any],
    what: str,
    run_dir: Path,
) -> None:
    """Merges ``values`` into ``target``, raising on a key whose value differs"""
    for key, value in values.items():
        if key in target and not _values_equal(target[key], value):
            raise ValueError(
                f"Accession run '{run_dir.name}' has a different value for the {what} "
                f"'{key}' ({value!r}) from an earlier accession run "
                f"({target[key]!r})"
            )
        target[key] = value


def _combined_from(accession_dir: Path) -> list[str] | None:
    """The accession runs a delivered combined accession was combined from"""
    try:
        metadata = json.loads((accession_dir / Metadata.FNAME).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    combined_from = metadata.get(COMBINED_FROM_KEY)
    return list(combined_from) if combined_from else None
