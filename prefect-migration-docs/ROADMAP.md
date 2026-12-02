# Prefect migration roadmap

AccessionFlow is moving to a workflow orchestrated by [Prefect](https://www.prefect.io/).
Each stage is driven today by one or two large API functions (`collate()`, `label()`,
`deidentify()`, `package()`, `store()`, …). Prefect needs smaller units to give each
piece of work its own retries, state and per-accession fan-out. Each large function is
therefore split into many small, single-purpose **step functions**.

- The step functions live in this repository, in the `api` packages of the core and of
  the source and store plugins.
- Prefect tasks and flows that wrap them are built in a **separate repository**. This
  repository has no Prefect code or dependency.
- The CLI keeps its current interface and moves onto the same step functions. Only the
  CLI is kept backwards compatible. The Python API, its import paths and the on-disk
  staging layout can change.

This document lists all the planned changes. [`CHANGELOG.md`](CHANGELOG.md) records the
changes that have been made.

## How to use this document

- Each phase and item has a status: `Planned`, `In progress` or `Done`.
- When a PR implements an item, it updates the item's status here and adds an entry to
  [`CHANGELOG.md`](CHANGELOG.md) in the same PR.
- Phases are worked on in order. Phases 1d and 2 are detailed. Later phases are
  outlines, detailed here when their work starts.
- A phase is removed from this document once it is done. Its record is in
  [`CHANGELOG.md`](CHANGELOG.md).
- Line numbers cited for current code are as of commit `670a0e4` on `main`.

## Design principles for step functions

These apply to every stage.

1. **One job per function.** A step has explicit inputs and an explicit return value. It
   has no CLI or click concerns, no logging set-up, and no loops or sleeps.
2. **No hidden out-parameters.** A step returns its results. It doesn't append to a
   list the caller passed in (as the Orthanc source's `errors=` argument does now).
3. **Per-accession unit of work.** Batch steps (discover, classify, group) take and
   return collections. The expensive or fallible steps (save, move, unlink, convert,
   upload) work on **one accession**, so that a flow can map them over the accessions
   with per-accession retries and state.
4. **Steps raise; composites collect.** A step raises when it fails. The `raise_errors`
   behaviour and the list of error messages move up into one shared helper,
   `for_each_accession`, used by the plain-Python composites.
5. **Injectable clocks.** Time-dependent steps (e.g. the run UID) take a `now`
   argument that defaults to the real clock, so tests and retries are
   deterministic.
6. **No Prefect in this repository.** Tasks and flows are built in the separate flows
   repository, which imports the step functions. `accessionflow` has no Prefect imports
   or dependency, and no step assumes how it will be wrapped: no Prefect decorators,
   loggers, contexts or result types.
7. **Steps are a documented public API.** The flows repository depends on them, so each
   step:
   - is exported from a documented module (`accessionflow.api.<stage>`, or a source or
     store plugin's `api` package) and listed in its `__all__`
   - has full type hints and a numpydoc docstring, and takes keyword arguments whose
     defaults match the CLI's
   - can be renamed or changed when needed, without a deprecation period. Every such
     change is recorded under **Step API** in [`CHANGELOG.md`](CHANGELOG.md) so the
     flows repository can follow it
8. **Arguments and results that pickle.** Step arguments and return values must
   round-trip through `pickle`, so the flows repository can use Prefect's result
   persistence, caching and process-based task runners. A contract test checks this
   for each step. Between stages, the hand-off is the staging directory's path, not
   in-memory objects.
9. **Safe to retry.** A task may be re-run after it failed part way. A per-accession step
   clears its own scratch directory under `__build__` before it starts. It leaves the
   output directory either untouched or complete, by building the accession and then
   moving it into place.
10. **One step sequence, two consumers.** Each stage has one plain-Python composite, a
    straight-line sequence of step calls, which the CLI uses (e.g. the folder source's
    `collate()`). This roadmap documents each stage's step order and per-accession unit,
    so the flows repository can wrap the same steps in the same order.
11. **Only the CLI is backwards compatible.** Commands, arguments, options, `ACFLOW_*`
    environment variables and defaults stay the same, and a snapshot test guards them.
    An option whose behaviour has to change stays accepted and is documented as
    deprecated (Phase 1 does this for `collate folder --unlink-source`). Every change
    in CLI behaviour is recorded in `CHANGELOG.md`.
    Nothing else is kept:
    - Python functions, signatures and import paths. A large function is replaced by
      its steps, not wrapped, and its callers and tests are updated in the same change
      (e.g. `Accession.from_paths` and `accessionflow/api/collate_api.py`).
    - The on-disk staging layout: directory names, `__build__`, manifests and metadata
      files. It can change where the steps need it to. Each change is recorded under
      **Staging layout** in [`CHANGELOG.md`](CHANGELOG.md), saying whether data staged
      by an earlier version must be drained before upgrading.

12. **Checks before side effects.** A step that only checks its arguments runs before
    any step that changes the file system, so that a run with invalid arguments fails
    without creating, moving or deleting anything. This matters most once collation
    moves its input files: a run that fails after the claim leaves them in the
    processing area. A step that has configuration is a `Step`
    (`accessionflow/api/step.py`): it is made with its configuration, which the caller
    checks with `check_configuration()` for every step of a run before any step acts,
    and it is run with `act(...)` on the run's data. `act` never checks the
    configuration itself; a step that needs what the check derives (e.g. the recursion
    plan) refuses to act if it wasn't checked. What a step creates that the run must
    dispose of, e.g. its build directory or a claim that failed, is disposed of by its
    `clean_up(..., error=...)`, which the caller registers on an `ExitStack` with
    `register_clean_up` as the step acts, so it runs however the run ends.

## Target layout

```text
accessionflow/api/staging.py       shared by all stages: build directory, move into
                                   place, per-accession runner
accessionflow/api/collate/         core, source-agnostic collate steps, one module per
                                   step group (replaces accessionflow/api/collate_api.py)
accessionflow/api/<stage>/         the same for each later stage
accessionflow/sources/<src>/api/   source-specific steps and the source's collate()
accessionflow/stores/<store>/api/  store-specific steps and the store's store()
accessionflow/cli/runner.py        shared CLI helpers: interval loop, summary logging,
                                   option checks
```

Prefect tasks and flows live in the flows repository, not here.

## Phases

The phases follow the pipeline order:
`collate (primary, then [secondary]) → label → [annotate] → [deidentify] → [package] → store`.

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Foundations: these documents, the shared `api/staging.py` and `cli/runner.py`. See [`CHANGELOG.md`](CHANGELOG.md) | Done |
| 1 | Collate, core and folder source. See [`CHANGELOG.md`](CHANGELOG.md#phase-1-collate-core-and-folder-source) | Done |
| 1b | Accession runs and the combine API. See [`CHANGELOG.md`](CHANGELOG.md#phase-1b-accession-runs-and-the-combine-api) | Done |
| 1c | Primary accessions and the metadata store. See [`CHANGELOG.md`](CHANGELOG.md#phase-1c-primary-accessions-and-the-metadata-store) | Done |
| 1d | [Secondary accessions](#phase-1d-secondary-accessions) | In progress |
| 2 | [Collate step API hand-off](#phase-2-collate-step-api-hand-off) to the flows repository, proving the pattern before it is repeated | Planned |
| 3 | [Collate, Orthanc source](#phase-3-collate-orthanc-source) | Planned |
| 4 | Attach: absorbed by [Phase 1d](#phase-1d-secondary-accessions) | Replaced |
| 5 | [Label](#phase-5-label) | Planned |
| 6 | [Annotate](#phase-6-annotate) | Planned |
| 7 | [Deidentify](#phase-7-deidentify) | Planned |
| 8 | [Package](#phase-8-package) | Planned |
| 9 | [Stores](#phase-9-stores) | Planned |
| 10 | [Wrap-up](#phase-10-wrap-up) | Planned |

Each of phases 3 and 5–9 ends with the same hand-off as Phase 2: exports, API reference
docs, the pickle and retry contract tests, an extension of the CLI snapshot test, and a
**Step API** changelog entry.

## Phase 1d: Secondary accessions

Status: In progress (2026-12-02): S1–S5 done. The next step, before Phase 2.

Imaging devices also produce **secondary** files, e.g. raw PET list-mode files, which
don't carry enough metadata to work out their project, subject and session on their
own. They are matched to a primary accession's skeleton in the metadata store
([Phase 1c](CHANGELOG.md#phase-1c-primary-accessions-and-the-metadata-store)) by the
skeleton's metadata and the file's path, and take that session's labels and metadata.
The matching is `attach`'s logic today: `api/attach_api.py::attach()` calls
`Accession.attach_files`, where a glob template filled in from the accession's metadata
selects the files, and an identity pattern, a regular expression with the named groups
`id`, `resource` and optionally `type`, matched against each file's path, gives the
acquisition and resource it belongs to. Secondary collation mirrors the two parts of
primary collation: a run of files into **secondary accession runs**, then **combining**
the secondary accession runs of each session.

Decided when it was planned:

- Two entries, mirroring the primary ones:
  `sources/folder/api/collate_secondary_accession_run.py::collate_secondary_accession_run`
  and `api/combine_secondary_accession_api.py::combine_secondary_accession_runs`.
- **A secondary run** claims a run of files as a primary run does (`ReserveRunUid`,
  `ClaimInputFiles`, into its own directory in the working directory), lists the
  skeletons in the metadata store, and matches the claimed files to them with
  `attach`'s logic. For each skeleton with matched files, it delivers a **secondary
  accession run**, `<name>_<run_uid>`, with the skeleton's labels and metadata and the
  matched files as resources, to the secondary accession-runs directory. Files that
  match no skeleton are moved to the unprocessed directory, with the reason recorded,
  as unrecognised files are.
- **The secondary combiner** runs the primary combine steps (`ListAccessionRuns`,
  `SelectQuietGroups`, `ReserveBuildDir`, `CombineAccessionRuns`, `DeliverCombined`)
  over the secondary accession-runs directory, delivering `<name>_<secondary_label>`
  to OUTPUT_DIR, beside the primary `<name>_<primary_label>`. Then it removes the
  session's copy in the metadata store, `metadata_store/<name>`, which isn't needed any
  more, then the accession runs. A group that fails has its accession runs moved to the
  error directory, as in the primary combiner.
- **The CLI:** options on `collate folder`, so one loop runs the primary run, the
  primary combine, the secondary run and the secondary combine in turn. The secondary
  part runs only when secondary inputs are given. The options: the secondary input
  paths and datatype; the glob and identity pattern (as `attach`'s `GLOB` and
  `ID_PATTERN`, with `--spaces-to-underscores`); `--secondary-runs-dir`, by default
  `OUTPUT_DIR/__secondary_runs__`; and `--secondary-label`, by default `secondary`. The
  wait period is shared with the primary combine. The CLI contract test's `ADDED` set
  gains them.
- **Phase 4 (Attach) is absorbed:** the matching moves into the secondary run's steps,
  and `attach_api.py`, with its `__metadata__/` YAML path
  (`Accession.from_metadata_yaml`), is retired. The `attach` command is under the CLI contract (principle 11), so what it
  becomes is settled in S5.

Decided in S1:

- A relative glob is resolved against each of the run's input roots, an absolute one
  against the files' original paths; either way the `glob` module (recursive `**`)
  runs over the run's claimed copy, so only the run's own files can be selected.
- The identity pattern is matched against each file's original absolute path, as
  `attach` does, so existing patterns keep working.
- A file is matched only if exactly one skeleton's glob selects it and the identity
  pattern matches its path. Any other file, including one that more than one skeleton
  selects, is left unmatched with the reason, for S2 to move to the unprocessed
  directory; it never fails its skeleton.
- A skeleton whose metadata can't fill in the glob is skipped with a warning. The glob
  is filled from the skeleton's saved (JSON) metadata, so the attributes of a DICOM
  value, e.g. `{PatientName.family_name}`, which `attach` can use on live metadata,
  aren't available.

Decided in S2:

- A secondary accession run carries only the acquisitions its files belong to. A file
  whose acquisition ID is one of its skeleton's acquisitions joins an acquisition of
  that ID and type, with the skeleton acquisition's metadata; any other gets a new
  acquisition, typed by the identity pattern's `type` group, or its ID.
- If the identity pattern has a `type` group, and it gives a file a different type from
  its skeleton's acquisition of the same ID, that is an error for the file: it is left
  in the unprocessed directory, with the reason, and reported. A pattern without a
  `type` group never clashes (`MatchedFile.acquisition_type` is then None).
- A run carries its skeleton's labels, UID, fields and metadata, without
  `__combined_from__`, which names the primary accession runs.
- A skeleton whose files can't all be built into its run (e.g. a resource clash under
  `on_resource_clash="error"`) has none of them built: they are left unprocessed, and
  the error reported. Unmatched files are left unprocessed with the reason
  (`unprocessed.json` reason `unmatched`), and only logged. Superseded in S4 for the
  files no skeleton selects: they aren't claimed, and stay in the input.

Decided in S3:

- Secondary files of a session that arrive after its copy in the metadata store was
  removed match nothing, and are left in the unprocessed directory (`unmatched`). The
  quiet period is what gives late files time to arrive. Superseded in S4: no skeleton
  selects them, so they stay in the input.
- No retention limit on the store's copies for now: a copy whose session never gets
  secondary files stays (see Phase 10).
- A group whose `<name>_<secondary_label>` is still in OUTPUT_DIR, e.g. after the
  session's primary accession was combined again, is an error, as in the primary
  combiner: its accession runs are moved to the error directory.
- The two combine entries share one composite, `combine_quiet_groups`, which differs
  only in the step after each delivery (`StoreMetadataSkeleton` or
  `RemoveMetadataSkeleton`). S4's CLI refuses a secondary label that is the same as the
  primary label.

Decided in S4:

- Secondary files no skeleton selects wait in the input, indefinitely: they often
  arrive before their primary accession is combined and its skeleton stored. So a
  secondary run selects before it claims (`MatchSecondaryFiles.select`), and claims
  only the files some skeleton's glob selects; with none, it reserves no run. A
  selected file that then fails (more than one skeleton, the identity pattern, the
  datatype, a type clash) is still claimed and left unprocessed, as waiting wouldn't
  fix it.
- `--secondary-input` must be in folders separate from `INPUT_PATHS`: an input whose
  fixed prefix (before any glob character) is the same as, or inside, another's is
  refused at start-up.
- The options are all `--secondary-*`, each with an `ACFLOW_SECONDARY_*` environment
  variable: `--secondary-input`, `--secondary-datatype`, `--secondary-glob`,
  `--secondary-id-pattern`, `--secondary-spaces-to-underscores`,
  `--secondary-runs-dir` (by default `OUTPUT_DIR/__secondary_runs__`) and
  `--secondary-label` (by default `secondary`, not the same as `--primary-label`).
  The secondary part shares `--working-dir`, `--unprocessed-dir`, `--error-dir`,
  `--metadata-store`, `--wait-period`, `--copy-mode` and `--on-resource-clash`, and
  runs after the primary combine in each loop, so the skeletons it stored are matched.

Decided in S5:

- `accessionflow attach` is a deprecated stub: it keeps its arguments, options and
  environment variables (principle 11), so existing scripts still parse, but fails
  (exit code 2) with how to move them onto `collate folder --secondary-*`.
- `api/attach_api.py`, its `__metadata__/` YAML path (`Accession.from_metadata_yaml`,
  `Accession.METADATA_DIR`) and `Accession.attach_files` are removed. `AttachedFiles`
  stays, only as the type of `Acquisition.attached`, which marks an acquisition as not
  primary.
- `cli/tests/test_cli.py::test_stage_and_upload`, an XNAT test left out until Phase 7,
  no longer runs `attach`; its raw-data files go back through `collate folder
  --secondary-*` in Phase 7.

**Steps.** Each one is reviewed and recorded on its own, and leaves the tests passing:

- **S1. Matching steps.** Done (2026-12-02), recorded in [`CHANGELOG.md`](CHANGELOG.md)
  (Step API). `ListMetadataSkeletons(metadata_store)` loads the store's skeletons;
  `MatchSecondaryFiles(datatype, glob, identity_pattern, spaces_to_underscores)`, whose
  `act(claimed_files, skeletons)` returns a `SecondaryMatches`: each skeleton's matched
  files (`MatchedFile`, with their acquisition ID, type and resource name), the
  unmatched files with their reasons, and the skipped skeletons
  (`api/collate/secondary.py`). The matching is in shared helpers
  (`helpers/attached_files.py`), which `Accession.attach_files` also used until S5
  removed it, so the two can't drift. A file that more than one skeleton selects is
  unmatched (see "Decided in S1").
- **S2. `collate_secondary_accession_run`.** Done (2026-12-02), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Step API). The composite: claim, list the skeletons,
  match, build each secondary accession run from its skeleton
  (`BuildSecondaryAccessionRuns`), deliver (`DeliverAccessionRuns`), and move what
  wasn't delivered to the unprocessed directory (`FinishClaim`, with the new reason
  `unmatched`), with the same error handling and clean-up as
  `collate_primary_accession_run` (see "Decided in S2").
- **S3. `combine_secondary_accession_runs`.** Done (2026-12-02), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Step API). The primary combine steps with the
  secondary label, and a new step, `RemoveMetadataSkeleton(metadata_store)`, after the
  delivery and before the accession runs are removed, through the composite
  `combine_quiet_groups` shared with `combine_primary_accession_runs` (see "Decided in
  S3").
- **S4. The CLI.** Done (2026-12-02), recorded in [`CHANGELOG.md`](CHANGELOG.md)
  (Added, Changed and Step API). The secondary options of `collate folder`, the loop
  order, and the CLI contract test; the secondary run selects before it claims (see
  "Decided in S4").
- **S5. Retire `attach`.** Done (2026-12-02), recorded in [`CHANGELOG.md`](CHANGELOG.md)
  (Removed, Deprecated, Staging layout and Step API). `attach_api.py`, the
  `__metadata__/` YAML path, `Accession.from_metadata_yaml` and
  `Accession.attach_files` are removed, and the `attach` command is a deprecated stub
  (see "Decided in S5").
- **S6. Docs.** `docs/source/sources/folder.rst` (secondary files and the secondary
  layout), `docs/source/stages/attach.rst`, `docs/source/concepts.rst`, the API
  reference, and Phase 2's export bullet.

**Open questions**, each settled in the step named:

- **Phase 9:** each store receives two accessions with the same labels,
  `<name>_<primary_label>` and `<name>_<secondary_label>`. Check that it adds the
  second one's resources to the same session.

## Phase 2: Collate step API hand-off

Status: Planned.

- Export the Phase 1, 1b, 1c and 1d steps and composites from
  `accessionflow.api.collate` (`__all__`), including the combine step classes,
  `StoreMetadataSkeleton` and the secondary steps, and document them, with the four
  entries `collate_primary_accession_run`, `combine_primary_accession_runs` (named by
  Phase 1c), `collate_secondary_accession_run` and `combine_secondary_accession_runs`
  (Phase 1d), in `docs/source/reference/api.rst`.
- **Pickle contract test**: each step's arguments and return values round-trip through
  `pickle`, including `Accession`, `FileSet`, `Path` and the option types, and so do
  the configured step objects (`Step`), after `check_configuration()`. This includes
  datatype classes, e.g. in `RecursionPlan.ignore_datatypes`: check that parametrised
  ones such as `DirectoryOf[Json]` pickle. Anything that
  fails is fixed here, not worked around in the flows repository.
- **Retry tests**: running `ClaimInputFiles.act` again with the same `run_uid` after it
  stopped part way claims the remaining files and nothing twice, and running
  `move_to_target` again after a failure part way through a save gives the same output
  as a clean run.
- Document that the flows repository chooses the files to collate (e.g. with
  `list_input_files`), and passes them to the collate API as `list[Path]`.
- Document the step order and per-accession unit for the flows repository (the table in
  Phase 1): the batch steps once, then one task per accession for `assign_labels` and
  `move_to_target`.
- Release, with a **Step API** changelog entry that names the new functions.

The tasks, flows, deployments and schedules are out of scope: they belong to the flows
repository. A Prefect schedule takes the place of `--loop` there.

## Phase 3: Collate, Orthanc source

Status: Planned. Outline.

The current entry points are `sources/orthanc/api/collate_api.py::collate()` (to be
renamed `collate_primary_accession_run.py::collate_primary_accession_run()`: Orthanc's
DICOM is a primary source, and the folder source's entry is renamed so in
[Phase 1b](CHANGELOG.md#phase-1b-accession-runs-and-the-combine-api) and
[Phase 1c](CHANGELOG.md#phase-1c-primary-accessions-and-the-metadata-store)) and
`sources/orthanc/staging.py::stage_studies()` (L63-526), which does all the work in
nested closures. The expected steps are:

- an Orthanc client (URL and credentials) that pickles, replacing the `get_json` and
  `_find_studies` closures, for the steps to take as an argument
- `snapshot_label_format(processed_label)`: the snapshot label's prefix, digest length
  and pattern (L155-168)
- `find_candidate_studies(client, to_process_label, processed_label) -> list[str]`
  (L127-153, L180, L243)
- `reset_changed_studies(client, processed_label, ...)`: removes the labels of processed
  studies that changed after they were staged (L187-241)
- per study, the unit a flow maps over:
  1. check that the study has settled (L270-288). Whether this becomes the combiner
     (`combine_primary_accession_api`, see Phase 1, [Combine](CHANGELOG.md#combine), and
     [Phase 1b](CHANGELOG.md#phase-1b-accession-runs-and-the-combine-api)),
     delivering accession runs as the folder source does, is decided in Phase 3. But
     the processed-label change detection relies on a study having been quiet for at
     least a second (L169-179), so that minimum stays inside the step, or the change
     detection is redesigned.
  2. map its series to acquisitions and resources, with the fallbacks and clash checks
     for missing SeriesNumber or SeriesDescription (L306-377)
  3. link the instances from Orthanc's storage directory (L388-417)
  4. write the resource manifest (L419-420)
  5. convert, if a conversion applies (L422-431)
  6. write the accession's metadata (L433-445)
  7. check that the study didn't change while it was staged (L449-465)
  8. move the accession into place (L466-482)
  9. apply the processed and snapshot labels (L483-505)
- remove the `errors` out-parameter (principle 2). Failed studies are reported through
  `for_each_accession`.

Orthanc's storage files don't change once written, so the Phase 1 claim step isn't
needed: the study labels already mark which studies a run has taken.

Like `collate folder` after [Store-neutral labels](CHANGELOG.md#store-neutral-labels) N1,
`collate orthanc` labels project, subject and session, with no store options.

Open: whether Orthanc staging can reference the files in place and reuse the Phase 1
save steps (`save_to_build_dir`, `move_to_target`), as the comment at
`sources/orthanc/api/collate_api.py:101` asks of `save_accessions_to_dir`, which the
removals step deleted.

## Phase 5: Label

Status: Planned. Outline. **To be replanned:** labelling has moved into collate
(`assign_labels`, Phase 1), so the `label` command is deprecated once every source
labels in collate, and kept until then (the Orthanc source, Phase 3). `label <store>`
becomes store-neutral first, in Phase 1 ([Store-neutral labels](CHANGELOG.md#store-neutral-labels),
N3). The split below
applies only if `label` is still needed by then.

The current entry point is `api/label_api.py::label()` (L65-333), called by each store's
`label` command (`stores/xnat/cli/label_cli.py`, `stores/folder/cli/label_cli.py`).
Split into listing the staged accessions and the UIDs already in `__invalid__`
(batch), then, per accession: loading and labelling it, and saving it (build, then move
into place) to the output directory, or to `__invalid__` if IDs are missing. The
existing helpers `_existing_invalid_uids` and `_acquisitions_with_several_resources`
become steps.

## Phase 6: Annotate

Status: Planned. Outline.

The current entry point is `api/annotate_api.py::annotate()` (L17-82). It is already
small: split into listing the staged accessions (batch), then, per accession, extracting
the fields from its metadata, saving it (build, then move into place) and unlinking its
source.

## Phase 7: Deidentify

Status: Planned. Outline.

The current entry point is `api/deidentify_api.py::deidentify()` (L32-228). Split into
loading the default recipes (`load_recipe_files` is already separate), then, per
accession: selecting the recipes for its project, de-identifying it, hashing its UID
(`_hash_uid`), saving it (build, then move into place), and writing its
re-identification record, encrypted if a key is given.

Phase 7 runs the XNAT server and deidentification tests again, which were left out
since 2026-11-26. In `cli/tests/test_cli.py`, the Phase 1 CLI step changed them
without running them: `collate folder` now labels (they give it `LABEL_ID_ARGS`), and
they look for the `<labels>_combined` directories and reid files that collate's
combined accessions give. Check those names first if they fail.

Phase 1's Store-neutral labels step N4 changed deidentify without running its tests:
recipes are selected by the accession's `project` label (not its first label), an
accession without one is refused, and `__store_levels__` replaced `__store_type__` in
`test_allowlist_never_removes_reserved_metadata`. Verify these first.

Phase 1d, S5 took the `attach` step out of `test_stage_and_upload`, as the `attach`
command became a deprecated stub: put its raw-data (`.ptd`) files back through
`collate folder --secondary-*`, with a `--secondary-glob` the skeleton's saved metadata
can fill in (not `{PatientName.family_name}`), and expect scan `602` again.

## Phase 8: Package

Status: Planned. Outline.

The current entry point is `api/package_api.py::package()` (L197-368). The per-accession
helper `_package_session` (L29-155) and the input-drift checks (`_file_states`,
`_session_files`, `_input_drift`) become steps, with `_package_session` split into
selecting, converting and saving the resources.

## Phase 9: Stores

Status: Planned. Outline.

The current entry points are the `store()` and `check_store()` functions of each store
plugin. Each starts with the step that names an accession in the store, added in
Phase 1 ([Store-neutral labels](CHANGELOG.md#store-neutral-labels), N2).

- `stores/xnat/api/store_api.py::store()` (L108-721) is the largest function in the
  code base. Its existing helpers (`select_files_to_upload`, `session_upload_verdict`,
  `repair_completed_message`, `_staged_upload_batch`, `_upload_session_fields`) become
  steps. The rest splits into connecting and listing (batch), then checking the
  session's identity, uploading, verifying and recording the outcome for one accession
  (per accession). The XNAT connection is passed in a form that pickles (principle 8).
- `stores/xnat/api/check_store_api.py::check_store()`
- `stores/folder/api/store_api.py::store()` (L25-128), with `_deposit_resource` as a step
- `stores/folder/api/check_store_api.py::check_store()`

## Phase 10: Wrap-up

Status: Planned.

- Rewrite the "Python API" and "Data that is already staged" sections of `MIGRATING.md`
  for the step API and any changes to the staging layout.
- Remove any internal helpers that are no longer used.
- Consider pruning stale copies from the metadata store, e.g. a maximum age, if it
  grows in practice: a copy whose session never gets secondary files stays (Phase 1d,
  S3). Likewise secondary input files no skeleton ever selects, which stay in the input
  (Phase 1d, S4).
- Consider a separate `combine` CLI stage, running `combine_primary_accession_runs` on
  its own schedule, if the flows repository shows it's needed (Phase 1b, A4).

## Open questions

- Within a stage, will the flows repository pass `Accession` objects between tasks
  (which needs them to pickle, and somewhere to store results), or should the batch
  steps also have variants that take and return paths? `Accession` objects do pickle
  (checked by C2's tests).
- Can the Orthanc source reuse the Phase 1 save steps (see Phase 3)?
- How does the flows repository pin its `accessionflow` version, and which release first
  publishes the collate step API?
- Two runs at the same time now build in separate directories and deliver run
  accessions with their own names, so collate never merges. Two combiners running at
  the same time could still combine the same group. Neither can overwrite the other's
  combined accession (the rename into place fails if it exists), but the second would
  move the group to the error directory. Is one combiner at a time a requirement, as
  `collate folder` gives, or does the combiner need a lock per group?
- Data for a session that arrives after it was combined now fails, because
  `<labels>_<primary_label>` exists, and goes to the error directory. Is that the
  workflow wanted, or should late data be delivered another way (e.g. a second
  combined accession)?
- Should the processing area's location be configurable? The CLI step added
  `--working-dir`, which moves it; is a separate file system for the input
  directories still a concern?
- A loaded accession's resource metadata merges the file's own fields over the saved
  ones the first time it is read (`Metadata.load` doesn't mark it read). The combiner
  stops this for its accession runs (2026-11-26, see `CHANGELOG.md`), but `label` and
  the later stages still read every file again, which adds the fields that
  `--dont-read-metadata` left out, can replace saved values, and is slow on a network
  file system. Should `Metadata.load` treat the saved file as complete, for every stage?
