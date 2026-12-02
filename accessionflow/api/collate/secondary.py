"""Matching a run's secondary files to the skeletons in the metadata store (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S1)

Secondary files, e.g. raw PET list-mode files, don't carry enough metadata to work out
their project, subject and session on their own. Each combine of the primary accession
runs keeps a metadata-only skeleton of each combined accession in the metadata store
(`StoreMetadataSkeleton`). A secondary run lists those skeletons
(`ListMetadataSkeletons`) and matches the files it claimed to them
(`MatchSecondaryFiles`), as ``attach`` does: a glob template filled in from a
skeleton's metadata selects its files, and an identity pattern matched against each
file's path gives the acquisition and resource it belongs to
(`accessionflow.helpers.attached_files`).
"""

import re
import typing as ty
from glob import escape, glob
from pathlib import Path

import attrs
from fileformats.core import DataType, FileSet, from_paths
from fileformats.core.exceptions import FormatMismatchError

from accessionflow.api.step import Step
from accessionflow.helpers.arg_types import datatype_converter
from accessionflow.helpers.attached_files import (
    check_identity_pattern,
    fill_glob,
    identify_attached,
)
from accessionflow.helpers.logging import logger
from accessionflow.helpers.run_uid import split_staged_name
from accessionflow.model.accession import Accession

from .claim import ClaimedFiles
from .combine import _to_path, check_metadata_store

__all__ = [
    "ListMetadataSkeletons",
    "MatchSecondaryFiles",
    "MatchedFile",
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
    acquisition_type : str
        the acquisition's type, from the pattern's ``type`` group, or the ID if it has
        none
    resource : str
        the name of the resource it belongs to, from the pattern's ``resource``
    """

    claimed: Path
    original: Path
    fileset: FileSet
    acquisition_id: str
    acquisition_type: str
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
    resource, and it is loaded as the datatype. Any other file is left unmatched, with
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
        claimed_paths = set(claimed.files)
        selected_by: dict[Path, list[str]] = {}
        skipped: dict[str, str] = {}
        for skeleton in skeletons:
            name = skeleton.staging_dirname()
            try:
                filled = fill_glob(
                    self.glob, skeleton.metadata, self.spaces_to_underscores
                )
            except (KeyError, IndexError, AttributeError, ValueError) as e:
                reason = (
                    f"its metadata can't fill in the glob '{self.glob}' "
                    f"({type(e).__name__}: {e})"
                )
                logger.warning("Skipping skeleton '%s': %s", name, reason)
                skipped[name] = reason
                continue
            for path in self._select(filled, claimed):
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
                    acquisition_type=acquisition_type,
                    resource=resource,
                )
            )
        return SecondaryMatches(
            matched={name: tuple(files) for name, files in sorted(matched.items())},
            unmatched=unmatched,
            skipped=skipped,
        )

    @staticmethod
    def _select(filled: str, claimed: ClaimedFiles) -> set[Path]:
        """The paths in the claimed copy that a filled-in glob selects"""
        if Path(filled).is_absolute():
            try:
                relative = Path(filled).relative_to(claimed.base)
            except ValueError:
                return set()  # outside the files the run claimed
            patterns = [escape(str(claimed.files_dir)) + "/" + str(relative)]
        else:
            patterns = [
                escape(str(root)) + "/" + filled for root in claimed.claimed_roots
            ]
        selected: set[Path] = set()
        for pattern in patterns:
            selected.update(Path(p) for p in glob(pattern, recursive=True))
        return selected
