"""Matching a run's secondary files to the skeletons in the metadata store, and
building them into secondary accession runs (see ``prefect-migration-docs/ROADMAP.md``,
Phase 1d, S1 and S2)

Secondary files, e.g. raw PET list-mode files, don't carry enough metadata to work out
their project, subject and session on their own. Each combine of the primary accession
runs keeps a metadata-only skeleton of each combined accession in the metadata store
(`StoreMetadataSkeleton`). A secondary run lists those skeletons
(`ListMetadataSkeletons`) and matches the files it claimed to them
(`MatchSecondaryFiles`), as ``attach`` does: a glob template filled in from a
skeleton's metadata selects its files, and an identity pattern matched against each
file's path gives the acquisition and resource it belongs to
(`accessionflow.helpers.attached_files`). Each skeleton's matched files are built into a
secondary accession run (`BuildSecondaryAccessionRuns`), ``<name>_<run_uid>``, which is
delivered to the secondary accession-runs directory (`DeliverAccessionRuns`).
"""

import os
import re
import typing as ty
from glob import escape, glob
from pathlib import Path

import attrs
from fileformats.core import DataType, FileSet, from_paths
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
    OnResourceClash,
    datatype_converter,
)
from accessionflow.helpers.attached_files import (
    check_identity_pattern,
    fill_glob,
    identify_attached,
)
from accessionflow.helpers.logging import logger
from accessionflow.helpers.run_uid import split_staged_name
from accessionflow.model.accession import Accession

from .claim import ClaimedFiles
from .combine import COMBINED_FROM_KEY, _to_path, check_metadata_store
from .save import move_to_target, warn_if_hardlinks_unavailable

__all__ = [
    "BuildSecondaryAccessionRuns",
    "DeliverAccessionRuns",
    "ListMetadataSkeletons",
    "MatchSecondaryFiles",
    "MatchedFile",
    "SecondaryAccessionRuns",
    "SecondaryMatches",
]


@attrs.define
class ListMetadataSkeletons(Step):
    """Lists the skeletons in the metadata store, the metadata-only copies of the
    combined primary accessions, ``<metadata_store>/<name>`` (`StoreMetadataSkeleton`)

    Hidden entries, entries whose names start with ``__`` (e.g. the store's build
    directory), files, and directories that aren't named as a skeleton, a bare
    ``<name>``, are skipped. A skeleton that can't be loaded is logged as an error and
    skipped, so that it doesn't stop the others being matched.

    `check_configuration` refuses a missing metadata store, or one that isn't a
    directory (`check_metadata_store`).

    Parameters
    ----------
    metadata_store : Path
        the directory the skeletons are kept in
    """

    metadata_store: Path | None = attrs.field(converter=_to_path)

    def _check_configuration(self) -> None:
        check_metadata_store(self.metadata_store)

    def act(self) -> list[Accession]:
        """Loads the skeletons

        Returns
        -------
        list[Accession]
            the skeletons, sorted by name, each with its labels, metadata and
            acquisitions, but no resources. Empty if the store doesn't exist

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        assert self.metadata_store is not None
        if not self.metadata_store.exists():
            return []
        skeletons = []
        for entry in sorted(self.metadata_store.iterdir()):
            if entry.name.startswith((".", "__")) or not entry.is_dir():
                continue
            try:
                _, suffix = split_staged_name(entry.name)
            except ValueError:
                suffix = "not a staged name"
            if suffix is not None:
                logger.debug("Skipping '%s', which isn't a skeleton", entry)
                continue
            try:
                skeletons.append(Accession.load(entry))
            except Exception as e:
                logger.error(
                    "Skipping skeleton '%s', which can't be loaded: %s", entry, e
                )
        return skeletons


@attrs.frozen
class MatchedFile:
    """A claimed secondary file, matched to a skeleton

    Attributes
    ----------
    claimed : Path
        its path in the run's claimed files
    original : Path
        its path before it was claimed, which the identity pattern was matched against
    fileset : FileSet
        the file, as the datatype
    acquisition_id : str
        the ID of the acquisition it belongs to, from the identity pattern's ``id``
    acquisition_type : str | None
        the acquisition's type, from the pattern's ``type`` group, or None if it has
        none
    resource : str
        the name of the resource it belongs to, from the pattern's ``resource``
    """

    claimed: Path
    original: Path
    fileset: FileSet
    acquisition_id: str
    acquisition_type: str | None
    resource: str


@attrs.frozen
class SecondaryMatches:
    """What `MatchSecondaryFiles` made of a run's claimed files

    Attributes
    ----------
    matched : dict[str, tuple[MatchedFile, ...]]
        the files matched to each skeleton, by its name, sorted by claimed path. Only
        the skeletons with matched files are included
    unmatched : dict[Path, str]
        each claimed file that wasn't matched, with the reason
    skipped : dict[str, str]
        each skeleton whose metadata couldn't fill in the glob, with the reason
    """

    matched: dict[str, tuple[MatchedFile, ...]] = attrs.field(factory=dict)
    unmatched: dict[Path, str] = attrs.field(factory=dict)
    skipped: dict[str, str] = attrs.field(factory=dict)


@attrs.define
class MatchSecondaryFiles(Step):
    """Matches a run's claimed secondary files to the skeletons in the metadata store

    For each skeleton, the glob template's ``{field}`` placeholders are filled in from
    the skeleton's metadata (`fill_glob`). A relative glob is resolved against each of
    the run's input roots, an absolute one against the files' original paths; either
    way it is run (with ``**`` matching any number of directories) over the run's
    claimed copy of the files, so only the run's own files are selected. A skeleton
    whose metadata can't fill in the glob is skipped, with a warning. The placeholders
    are filled from the skeleton's saved metadata, so they can't use the attributes of
    a DICOM value, e.g. ``{PatientName.family_name}``, as ``attach`` can on the files'
    own metadata.

    A file selected by exactly one skeleton is matched to it: the identity pattern is
    matched against its original path (`identify_attached`), giving its acquisition and
    resource (and its type, if the pattern has a ``type`` group), and it is loaded as
    the datatype. Any other file is left unmatched, with
    the reason: selected by no skeleton, selected by more than one, a path the identity
    pattern doesn't match, or a file that isn't of the datatype. Each file is one
    fileset.

    `check_configuration` refuses an empty glob, and an identity pattern that isn't a
    valid regular expression or lacks the ``id`` or ``resource`` group
    (`check_identity_pattern`).

    Parameters
    ----------
    datatype : type[FileSet]
        the datatype of the secondary files, or its MIME-like name
    glob : str
        the glob template that selects a skeleton's files, e.g. ``'{PatientID}/*.ptd'``
    identity_pattern : str
        the regular expression matched against each selected file's original path, with
        the named groups ``id`` and ``resource``, and optionally ``type``
    spaces_to_underscores : bool, optional
        whether spaces in the filled-in glob are replaced with underscores, by default
        False
    """

    datatype: type[DataType] = attrs.field(converter=datatype_converter)
    glob: str
    identity_pattern: str
    spaces_to_underscores: bool = False
    _pattern: re.Pattern[str] | None = attrs.field(
        default=None, init=False, repr=False, eq=False
    )

    def _check_configuration(self) -> None:
        if not self.glob:
            raise ValueError("The glob of the secondary files can't be empty")
        self._pattern = check_identity_pattern(self.identity_pattern)

    def act(
        self, claimed: ClaimedFiles, skeletons: ty.Sequence[Accession]
    ) -> SecondaryMatches:
        """Matches the claimed files

        Parameters
        ----------
        claimed : ClaimedFiles
            the run's claimed files, from `ClaimInputFiles`
        skeletons : Sequence[Accession]
            the skeletons, from `ListMetadataSkeletons`

        Returns
        -------
        SecondaryMatches
            the matched files of each skeleton, the files that weren't matched, and the
            skeletons that were skipped

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        assert self._pattern is not None
        has_type = "type" in self._pattern.groupindex
        claimed_paths = set(claimed.files)
        selected_by: dict[Path, list[str]] = {}
        skipped: dict[str, str] = {}
        for skeleton in skeletons:
            name = skeleton.staging_dirname()
            filled = self._fill(skeleton, skipped)
            if filled is None:
                continue
            # Over the claimed copy: an absolute glob names the files' original paths
            for path in _glob_under(
                filled, claimed.base, claimed.files_dir, claimed.claimed_roots
            ):
                if path in claimed_paths:
                    selected_by.setdefault(path, []).append(name)
        matched: dict[str, list[MatchedFile]] = {}
        unmatched: dict[Path, str] = {}
        for path in sorted(claimed_paths):
            names = selected_by.get(path, [])
            if not names:
                unmatched[path] = "selected by no skeleton's glob"
                continue
            if len(names) > 1:
                unmatched[path] = (
                    "selected by the globs of more than one skeleton ("
                    + ", ".join(f"'{n}'" for n in names)
                    + ")"
                )
                continue
            original = claimed.files[path]
            try:
                acquisition_id, acquisition_type, resource = identify_attached(
                    str(original), self._pattern
                )
            except ValueError as e:
                unmatched[path] = str(e)
                continue
            try:
                (fileset,) = from_paths([path], self.datatype)
            except FormatMismatchError as e:
                unmatched[path] = f"isn't a {self.datatype.__name__} ({e})"
                continue
            matched.setdefault(names[0], []).append(
                MatchedFile(
                    claimed=path,
                    original=original,
                    fileset=fileset,
                    acquisition_id=acquisition_id,
                    acquisition_type=acquisition_type if has_type else None,
                    resource=resource,
                )
            )
        return SecondaryMatches(
            matched={name: tuple(files) for name, files in sorted(matched.items())},
            unmatched=unmatched,
            skipped=skipped,
        )

    def select(
        self,
        input_files: ty.Sequence[Path],
        source_roots: ty.Sequence[Path] | None,
        skeletons: ty.Sequence[Accession],
    ) -> list[Path]:
        """Selects the input files that some skeleton's glob selects, before they are
        claimed, so that a run claims only the files it can match, and the others stay
        in the input for a later run, e.g. until the primary accession they belong to
        has been combined and its skeleton stored

        Parameters
        ----------
        input_files : Sequence[Path]
            the listed input files, e.g. from `list_input_files`
        source_roots : Sequence[Path], optional
            the directories the files were listed from, which a relative glob is
            resolved against. By default the files' own directories, as in
            `ClaimInputFiles`
        skeletons : Sequence[Accession]
            the skeletons, from `ListMetadataSkeletons`

        Returns
        -------
        list[Path]
            the selected input files, in the order given

        Raises
        ------
        RuntimeError
            if `check_configuration` hasn't been called
        """
        self._require_checked()
        if not input_files:
            return []
        roots = [
            Path(r).absolute()
            for r in (source_roots or sorted({Path(f).parent for f in input_files}))
        ]
        base = Path(os.path.commonpath(roots))
        selected: set[Path] = set()
        for skeleton in skeletons:
            filled = self._fill(skeleton, {})
            if filled is not None:
                selected.update(_glob_under(filled, base, base, roots))
        return [f for f in input_files if Path(f).absolute() in selected]

    def _fill(self, skeleton: Accession, skipped: dict[str, str]) -> str | None:
        """The glob, filled in from the skeleton's metadata, or None if it can't be,
        with the reason recorded in ``skipped``"""
        try:
            return fill_glob(self.glob, skeleton.metadata, self.spaces_to_underscores)
        except (KeyError, IndexError, AttributeError, ValueError) as e:
            name = skeleton.staging_dirname()
            reason = (
                f"its metadata can't fill in the glob '{self.glob}' "
                f"({type(e).__name__}: {e})"
            )
            if name not in skipped:
                logger.warning("Skipping skeleton '%s': %s", name, reason)
            skipped[name] = reason
            return None


def _glob_under(
    filled: str, original_base: Path, base: Path, roots: ty.Sequence[Path]
) -> set[Path]:
    """The paths a filled-in glob selects: a relative glob under each of ``roots``, and
    an absolute one, which names original paths under ``original_base``, at the same
    place under ``base`` (nothing, if it isn't under ``original_base``). The fixed
    part of each pattern is escaped, so a directory name with ``[`` or ``*`` can't
    break it"""
    if Path(filled).is_absolute():
        try:
            relative = Path(filled).relative_to(original_base)
        except ValueError:
            return set()  # outside the files listed
        patterns = [escape(str(base)) + "/" + str(relative)]
    else:
        patterns = [escape(str(root)) + "/" + filled for root in roots]
    selected: set[Path] = set()
    for pattern in patterns:
        selected.update(Path(p) for p in glob(pattern, recursive=True))
    return selected


@attrs.frozen
class SecondaryAccessionRuns:
    """What `BuildSecondaryAccessionRuns` built

    Attributes
    ----------
    accessions : tuple[Accession, ...]
        a secondary accession run per skeleton with matched files, sorted by name
    unbuilt : dict[Path, str]
        each matched file that wasn't built into a run, with the reason
    errors : tuple[str, ...]
        an error message for each skeleton whose files couldn't be built into a run, and
        for each file whose type clashed with its skeleton's acquisition
    """

    accessions: tuple[Accession, ...] = attrs.field(converter=tuple, factory=tuple)
    unbuilt: dict[Path, str] = attrs.field(factory=dict)
    errors: tuple[str, ...] = attrs.field(converter=tuple, factory=tuple)


@attrs.define
class BuildSecondaryAccessionRuns(Step):
    """Builds each skeleton's matched files into a secondary accession run

    A run starts from its skeleton's labels, UID and fields (`Accession.new_empty`), with
    the run's UID, and carries the skeleton's metadata, without `COMBINED_FROM_KEY`, which
    names the primary accession runs. It holds only the acquisitions its files belong to:

    - a file whose acquisition ID is one of the skeleton's acquisitions is added to an
      acquisition of that ID and type, which carries the skeleton acquisition's
      metadata. If the identity pattern gave the file a different type, it isn't built,
      and the reason is recorded
    - any other file is added to a new acquisition, with the type the pattern gave it,
      or its ID if the pattern has no ``type`` group

    A skeleton whose files can't all be added, e.g. two files with the same acquisition
    and resource under ``on_resource_clash="error"``, has none of them built, with the
    error recorded for each. Its configuration needs no checks.

    Parameters
    ----------
    on_resource_clash : OnResourceClash | Sequence[ClashSpec], optional
        what to do when two files have the same acquisition and resource, by default
        "error"
    """

    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error"

    def act(
        self,
        matches: SecondaryMatches,
        skeletons: ty.Sequence[Accession],
        run_uid: str,
    ) -> SecondaryAccessionRuns:
        """Builds the runs

        Parameters
        ----------
        matches : SecondaryMatches
            the matched files, from `MatchSecondaryFiles`
        skeletons : Sequence[Accession]
            the skeletons they were matched to, from `ListMetadataSkeletons`
        run_uid : str
            the run's UID, given to the runs

        Returns
        -------
        SecondaryAccessionRuns
            the runs, the files that weren't built into one with the reasons, and the
            error messages
        """
        by_name = {s.staging_dirname(): s for s in skeletons}
        accessions = []
        unbuilt: dict[Path, str] = {}
        errors: list[str] = []
        for name, files in sorted(matches.matched.items()):
            skeleton = by_name[name]
            try:
                run, clashes = self._build(skeleton, files, run_uid)
            except Exception as e:
                reason = (
                    f"couldn't be built into the secondary accession run of '{name}': "
                    f"{type(e).__name__}: {e}"
                )
                logger.error("The secondary files of '%s' %s", name, reason)
                errors.append(f"The secondary files of '{name}' {reason}")
                unbuilt.update((f.claimed, reason) for f in files)
                continue
            for path, reason in clashes.items():
                logger.error("Secondary file '%s' wasn't built: %s", path.name, reason)
                errors.append(f"Secondary file '{path.name}' wasn't built: {reason}")
            unbuilt.update(clashes)
            if run is not None:
                accessions.append(run)
        return SecondaryAccessionRuns(
            accessions=accessions, unbuilt=unbuilt, errors=errors
        )

    def _build(
        self, skeleton: Accession, files: ty.Sequence[MatchedFile], run_uid: str
    ) -> tuple[Accession | None, dict[Path, str]]:
        """Builds one skeleton's run, returning it (None if no file was added) and the
        files whose type clashed, with the reasons"""
        run = skeleton.new_empty()
        run.run_uid = run_uid
        clashes: dict[Path, str] = {}
        # The metadata is gathered in plain dicts and set at the end: reading the run's
        # metadata before its acquisitions are added would stop it collating theirs
        acquisition_metadata: dict[str, dict[str, ty.Any]] = {}
        for matched in files:
            skeleton_acquisition = skeleton.acquisitions.get(matched.acquisition_id)
            if skeleton_acquisition is None:
                acquisition_type = matched.acquisition_type or matched.acquisition_id
            else:
                acquisition_type = skeleton_acquisition.type
                if (
                    matched.acquisition_type is not None
                    and matched.acquisition_type != acquisition_type
                ):
                    clashes[matched.claimed] = (
                        f"the identity pattern gave it the type "
                        f"'{matched.acquisition_type}', but acquisition "
                        f"'{matched.acquisition_id}' of '{skeleton.staging_dirname()}' "
                        f"is of type '{acquisition_type}'"
                    )
                    continue
                acquisition_metadata[matched.acquisition_id] = dict(
                    skeleton_acquisition.metadata
                )
            run.add_resource(
                matched.acquisition_id,
                acquisition_type,
                matched.resource,
                matched.fileset,
                on_clash=self.on_resource_clash,
            )
        if not run.acquisitions:
            return None, clashes
        for acquisition_id, metadata in acquisition_metadata.items():
            run.acquisitions[acquisition_id].metadata.update(metadata)
        run.metadata.update(
            {k: v for k, v in dict(skeleton.metadata).items() if k != COMBINED_FROM_KEY}
        )
        return run, clashes


@attrs.define
class DeliverAccessionRuns(Step):
    """Delivers accessions that are already labelled, e.g. secondary accession runs, to
    the target directory, each as ``<name>_<run_uid>`` (`move_to_target`): saved into
    the run's build directory, ``<output_dir>/__build__/<run_uid>/``, renamed into
    place, and their claimed files deleted. An accession that fails is skipped, and its
    files stay in the run directory; pass the failures to `FinishClaim` as ``failed``.
    `clean_up` removes the build directory. Its configuration needs no checks

    Parameters
    ----------
    output_dir : Path
        the target directory, e.g. the secondary accession-runs directory
    copy_mode : FileSet.CopyMode, optional
        how the files are saved, by default hard-linked if possible, otherwise copied
    raise_errors : bool, optional
        whether to raise the first failure instead of skipping the accession. The
        accessions before it have already been delivered
    """

    output_dir: Path = attrs.field(converter=Path)
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy
    raise_errors: bool = False

    def act(
        self,
        accessions: ty.Sequence[Accession],
        run_uid: str,
        claimed: ClaimedFiles,
    ) -> list[tuple[Accession, str]]:
        """Delivers the accessions

        Parameters
        ----------
        accessions : Sequence[Accession]
            the labelled accessions, e.g. from `BuildSecondaryAccessionRuns`
        run_uid : str
            the run's UID, which names its build directory
        claimed : ClaimedFiles
            the run's claim, from `ClaimInputFiles`

        Returns
        -------
        list[tuple[Accession, str]]
            each accession that failed, with its error message, in order. Empty if all
            were delivered
        """
        build_dir = prepare_build_dir(self.output_dir, run_uid)
        warn_if_hardlinks_unavailable(accessions, build_dir, self.copy_mode)
        return for_each_accession(
            accessions,
            lambda accession: move_to_target(
                accession, build_dir, self.output_dir, claimed, copy_mode=self.copy_mode
            ),
            "Delivering secondary accession runs",
            raise_errors=self.raise_errors,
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
