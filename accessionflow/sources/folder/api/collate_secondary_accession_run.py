"""Collates one secondary accession run: secondary files found in local or mounted
folders, which can't be labelled on their own, matched to the skeletons in the metadata
store and delivered to the secondary accession-runs directory (see
``prefect-migration-docs/ROADMAP.md``, Phase 1d, S2)"""

import typing as ty
from contextlib import ExitStack
from pathlib import Path

from fileformats.core import FileSet

from accessionflow.api.collate import (
    BuildSecondaryAccessionRuns,
    ClaimInputFiles,
    DeliverAccessionRuns,
    FinishClaim,
    ListMetadataSkeletons,
    MatchSecondaryFiles,
    ReserveRunUid,
)
from accessionflow.helpers.arg_types import ClashSpec, OnResourceClash
from accessionflow.helpers.logging import logger

__all__ = ["collate_secondary_accession_run"]


def collate_secondary_accession_run(
    input_files: ty.Sequence[Path],
    output_dir: Path,
    working_dir: Path,
    unprocessed_dir: Path,
    error_dir: Path,
    metadata_store: Path,
    datatype: type[FileSet] | str,
    glob: str,
    identity_pattern: str,
    *,
    source_roots: ty.Sequence[Path] | None = None,
    spaces_to_underscores: bool = False,
    on_resource_clash: OnResourceClash | ty.Sequence[ClashSpec] = "error",
    copy_mode: FileSet.CopyMode = FileSet.CopyMode.hardlink_or_copy,
    raise_errors: bool = False,
) -> list[str]:
    """Collates one secondary accession run: the given secondary files, matched to the
    skeletons of the primary accessions in the metadata store, into secondary accession
    runs delivered to the output directory, the secondary accession-runs directory, as
    ``<name>_<run_uid>``. Runs the secondary collate steps in order (see
    ``prefect-migration-docs/ROADMAP.md``, Phase 1d)

    1. Makes each step with its configuration, and checks every step's configuration
       (`Step.check_configuration`), e.g. the identity pattern and the metadata store,
       before anything is changed.
    2. Lists the skeletons in the metadata store (`ListMetadataSkeletons`), and
       selects the files some skeleton's glob selects (`MatchSecondaryFiles.select`).
       The others stay in the input for a later run, e.g. until the primary accession
       they belong to has been combined and its skeleton stored, or for good if it
       never is. If none is selected, nothing is changed.
    3. Reserves the run's UID by creating its directory, ``<working_dir>/<run_uid>/``
       (`ReserveRunUid`), with another UID if one is taken.
    4. Claims the selected files into the run's directory (`ClaimInputFiles`), and
       matches them to the skeletons (`MatchSecondaryFiles`): a file is matched if
       exactly one skeleton's glob selects it, the identity pattern matches its
       original path, and it is of the datatype.
    5. Builds each skeleton's matched files into a secondary accession run, with the
       skeleton's labels and metadata, holding only the acquisitions the files belong
       to (`BuildSecondaryAccessionRuns`). A file whose acquisition is one of the
       skeleton's takes that acquisition's type and metadata, unless the identity
       pattern gave it a different type, which leaves it unprocessed.
    6. Builds each run in ``<output_dir>/__build__/<run_uid>/`` and moves it to
       ``<output_dir>/<name>_<run_uid>/`` (`DeliverAccessionRuns`).
    7. Moves the claimed files that weren't delivered (selected by more than one
       skeleton, not matched by the identity pattern, not of the datatype, not built,
       or of a run that failed) to ``<unprocessed_dir>/<run_uid>/``, with the reason
       for each in its ``unprocessed.json`` (`FinishClaim`).

    Each step's clean-up (`Step.clean_up`) is registered as the step acts, and runs
    when the run ends, in reverse order. If a step raises, including the claim part
    way, the run's claimed files are moved to ``<error_dir>/<run_uid>/``
    (`ClaimInputFiles.clean_up`) and the error is raised. Either way, the build
    directory is removed (`DeliverAccessionRuns.clean_up`), and so is the run's
    directory if nothing is left in it (`ReserveRunUid.clean_up`). An interrupt (e.g.
    Ctrl-C) leaves the claim in the working directory.

    Errors are returned rather than logged: the caller summarises them. The claimed
    files that weren't matched, and the skeletons that were skipped, are logged as
    warnings.

    Parameters
    ----------
    input_files : Sequence[Path]
        the secondary files to collate, e.g. from `list_input_files`
    output_dir : Path
        the secondary accession-runs directory the runs are delivered to
    working_dir : Path
        the directory each run's claimed files are moved into
    unprocessed_dir : Path
        the directory a run's files that weren't delivered are moved to
    error_dir : Path
        the directory the claimed files of a run that raised are moved to
    metadata_store : Path
        the directory the skeletons of the primary accessions are kept in
    datatype : type[FileSet] | str
        the datatype of the secondary files, or its MIME-like name
    glob : str
        the glob template that selects a skeleton's files, with ``{field}``
        placeholders filled in from its metadata, e.g. ``'{PatientID}/*.ptd'``. A
        relative glob is resolved against each input root, an absolute one against the
        files' original paths
    identity_pattern : str
        the regular expression matched against each selected file's original path, with
        the named groups ``id`` (the acquisition ID) and ``resource`` (the resource
        name), and optionally ``type`` (the acquisition type)
    source_roots : Sequence[Path], optional
        the directories the files were listed from (`ClaimInputFiles`), which a
        relative glob is resolved against
    spaces_to_underscores : bool, optional
        whether spaces in the filled-in glob are replaced with underscores
    on_resource_clash : OnResourceClash | Sequence[ClashSpec], optional
        what to do when two files have the same acquisition and resource, by default
        "error", which leaves the skeleton's files unprocessed
    copy_mode : FileSet.CopyMode, optional
        how the files are saved, by default hard-linked if possible, otherwise copied
    raise_errors : bool, optional
        whether a run that fails to be delivered raises, which abandons the run, instead
        of being skipped

    Returns
    -------
    list[str]
        an error message for each skeleton whose files couldn't be built into a run,
        each file whose type clashed with its skeleton's acquisition, and each run that
        wasn't delivered. Empty if there were none

    Raises
    ------
    ValueError
        if a step's configuration is invalid. Nothing has been changed
    RuntimeError
        if no unused run UID could be made. Nothing has been claimed
    """
    reserve = ReserveRunUid(working_dir)
    claim = ClaimInputFiles(working_dir, error_dir)
    list_skeletons = ListMetadataSkeletons(metadata_store)
    match = MatchSecondaryFiles(
        datatype, glob, identity_pattern, spaces_to_underscores=spaces_to_underscores
    )
    build = BuildSecondaryAccessionRuns(on_resource_clash)
    deliver = DeliverAccessionRuns(
        output_dir, copy_mode=copy_mode, raise_errors=raise_errors
    )
    finish = FinishClaim(unprocessed_dir)
    # Every step's configuration is checked before anything is changed
    for step in (reserve, claim, list_skeletons, match, build, deliver, finish):
        step.check_configuration()

    # Only the files some skeleton selects are claimed, the others stay in the input
    skeletons = list_skeletons.act()
    input_files = match.select(input_files, source_roots, skeletons)
    if not input_files:
        return []
    with ExitStack() as stack:
        run_uid = reserve.act()
        reserve.register_clean_up(stack, run_uid)
        # Before the claim acts, so that a claim that raises part way is moved too
        claim.register_clean_up(stack, run_uid)
        claimed = claim.act(input_files, run_uid, source_roots)
        matches = match.act(claimed, skeletons)
        built = build.act(matches, skeletons, run_uid)
        # Before the delivery acts, so that a build directory left part way is removed
        deliver.register_clean_up(stack, run_uid)
        failed = deliver.act(built.accessions, run_uid, claimed)
        finish.register_clean_up(stack)
        finish.act(claimed, failed, unmatched={**matches.unmatched, **built.unbuilt})
    if matches.unmatched:
        logger.warning(
            "%s secondary files weren't matched to a skeleton in '%s'",
            len(matches.unmatched),
            metadata_store,
        )
    return list(built.errors) + [message for _, message in failed]
