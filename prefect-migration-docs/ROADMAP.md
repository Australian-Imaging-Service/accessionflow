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
- Phases are worked on in order. Phases 1c and 2 are detailed. Later phases are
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
`collate → [attach] → label → [annotate] → [deidentify] → [package] → store`.

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Foundations: these documents, the shared `api/staging.py` and `cli/runner.py`. See [`CHANGELOG.md`](CHANGELOG.md) | Done |
| 1 | Collate, core and folder source. See [`CHANGELOG.md`](CHANGELOG.md#phase-1-collate-core-and-folder-source) | Done |
| 1b | Accession runs and the combine API. See [`CHANGELOG.md`](CHANGELOG.md#phase-1b-accession-runs-and-the-combine-api) | Done |
| 1c | [Primary accessions and the metadata store](#phase-1c-primary-accessions-and-the-metadata-store) | In progress |
| 2 | [Collate step API hand-off](#phase-2-collate-step-api-hand-off) to the flows repository, proving the pattern before it is repeated | Planned |
| 3 | [Collate, Orthanc source](#phase-3-collate-orthanc-source) | Planned |
| 4 | [Attach](#phase-4-attach) | Planned |
| 5 | [Label](#phase-5-label) | Planned |
| 6 | [Annotate](#phase-6-annotate) | Planned |
| 7 | [Deidentify](#phase-7-deidentify) | Planned |
| 8 | [Package](#phase-8-package) | Planned |
| 9 | [Stores](#phase-9-stores) | Planned |
| 10 | [Wrap-up](#phase-10-wrap-up) | Planned |

Each of phases 3–9 ends with the same hand-off as Phase 2: exports, API reference docs,
the pickle and retry contract tests, an extension of the CLI snapshot test, and a
**Step API** changelog entry.

## Phase 1c: Primary accessions and the metadata store

Status: In progress (2026-12-01): P1–P3 done. The next step, before Phase 2.

The folder collate is for a **primary** file source: files that carry enough metadata to
work out their project, subject, session, etc., e.g. DICOM. So its two entries are named
for it. Secondary files, which can't be labelled on their own (e.g. raw PET list-mode
files), are attached later from the primary accessions' metadata (Phase 4, `attach`).
So the combine entry keeps a metadata-only copy of each combined accession in a
**metadata store**, for that process to read, separate from the staging directories
the later stages consume.

Decided when it was planned:

- The metadata-only copy is a **skeleton**, as `--unlink-source keep-metadata` leaves:
  the accession directory with its `__METADATA__.json` and `__FIELDS__.json`, and each
  acquisition directory with its `__METADATA__.json` (which holds the metadata collated
  from its resources), but no resource directories. `Accession.load` already loads
  skeletons, and `attach` already uses them.
- In the store, a copy is named `<name>`, the hash of the labels alone, so it can be
  found by its labels; a newer combine of the same session replaces it atomically.
- `metadata_store` is **required**: a parameter of `combine_primary_accession_runs`,
  and in `collate folder` `--metadata-store` (`ACFLOW_METADATA_STORE`), by default
  `OUTPUT_DIR/__metadata_store__`.
- The modules and the entry functions are renamed; the steps keep their source-neutral
  names.

Decided in P3:

- The skeleton is built in the store's own `metadata_store/__build__/<run_uid>/`, not
  in the combine run's build directory, so the rename into place is on one file
  system even when the store is on another disk from OUTPUT_DIR.
- If storing the metadata fails after the combined accession is delivered, the group's
  clean-up moves its accession runs to the error directory, as for any other failure,
  and the combined accession stays delivered.
- The skeleton holds the metadata files as they were saved, reserved keys
  (`__labels__`, `__store_levels__`, `__combined_from__`, …) included, and nothing
  else, until Phase 4 decides whether `attach` reads the store.

**Steps.** Each one is reviewed and recorded on its own, and leaves the tests passing:

- **P1. Rename the primary collate entry.** Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Removed and Step API).
  `sources/folder/api/collate_accession_run.py` becomes
  `collate_primary_accession_run.py`, and `collate_accession_run()`
  `collate_primary_accession_run()`. Its exports, the folder `collate_cli.py`, the
  tests (`sources/folder/tests/test_collate_accession_run.py` becomes
  `test_collate_primary_accession_run.py`; the callers in `api/tests/collate/runs.py`
  and `test_collate_cli.py`), the docstrings, `docs/source/reference/api.rst` and
  `docs/source/sources/folder.rst` follow, as do the patched name in
  `cli/tests/test_loop_interval.py` and the comment in `api/label_api.py`.
- **P2. Rename the combine entry.** Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Removed and Step API).
  `accessionflow/api/combine_accession_api.py` becomes
  `combine_primary_accession_api.py`, and `combine_accession_runs`
  `combine_primary_accession_runs`, exported from `accessionflow.api`. The folder
  `collate_cli.py`, the tests (`api/tests/test_combine_accession_api.py` becomes
  `test_combine_primary_accession_api.py`; `runs.py`, `test_collate_cli.py` and the
  docstring of `api/tests/collate/test_combine.py`), the docs and the docstring of
  `collate_primary_accession_run` follow.
- **P3. The metadata store.** Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Added, Changed, Step API and Staging layout).
  - A step, `StoreMetadataSkeleton(metadata_store)` (`api/collate/combine.py`): its
    check refuses a missing `metadata_store`, or one that isn't a directory;
    `act(delivered_dir, run_uid) -> Path` copies the delivered combined accession's
    skeleton into the store's build directory, `metadata_store/__build__/<run_uid>/`
    (see "Decided in P3"), then moves it into `metadata_store/<name>`, replacing an
    existing copy (the old one is renamed aside, the new one renamed in, then the old
    one removed), so a reader never sees a partial copy. Its `clean_up` removes the store's build directory. The
    skeleton copy is a model helper next to `Accession.unlink(keep_metadata=...)`,
    `Accession.copy_metadata_skeleton(session_dir, dest)`, and a test checks the two
    give the same files.
  - `combine_primary_accession_runs(runs_dir, output_dir, error_dir, metadata_store,
    quiet_period, primary_label, *, ...)` takes the store, and for each group runs:
    combine, deliver, store the metadata, then remove the accession runs.
  - `collate folder` gets `--metadata-store` (`ACFLOW_METADATA_STORE`), by default
    `OUTPUT_DIR/__metadata_store__`, which the later stages skip like the other
    `__…__` directories. The CLI contract test's `ADDED` set gains it.
  - Tests: the skeleton's contents (no resource directories; it loads with
    `Accession.load`); a later combine of the same session replaces the copy; the
    store's copy has the delivered accession's labels; the CLI default and environment
    variable.
- **P4. Docs.** `docs/source/sources/folder.rst` ("Accession runs and combining")
  describes the metadata store; `docs/source/concepts.rst` the staging layout;
  `docs/source/reference/api.rst` the renamed entries;
  and Phase 2's export bullet the new names and `StoreMetadataSkeleton`. The
  [`CHANGELOG.md`](CHANGELOG.md) entries were made with P1–P3.

**Open questions**, each settled in the step named:

- **Phase 4:** whether `attach` reads the metadata store is decided when Phase 4 is
  planned.

## Phase 2: Collate step API hand-off

Status: Planned.

- Export the Phase 1, 1b and 1c steps and composites from `accessionflow.api.collate`
  (`__all__`), including the combine step classes and `StoreMetadataSkeleton`, and
  document them, with the two entries `collate_primary_accession_run` and
  `combine_primary_accession_runs` (named by Phase 1c), in
  `docs/source/reference/api.rst`.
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
[Phase 1c](#phase-1c-primary-accessions-and-the-metadata-store)) and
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
     (`combine_accession_api`, see Phase 1, [Combine](CHANGELOG.md#combine), and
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

## Phase 4: Attach

Status: Planned. Outline.

The current entry point is `api/attach_api.py::attach()` (L14-129). It runs two near
identical loops: one over the staged accessions, and one over metadata-only accessions
rebuilt from the YAML files in `__metadata__/` for accessions whose directories have
been removed. Split into listing both kinds of accession (batch), then one step per
accession that attaches the matching files, saves the accession and unlinks the
attached source files. The second loop then goes away.

The metadata store of [Phase 1c](#phase-1c-primary-accessions-and-the-metadata-store),
the skeletons of the combined primary accessions, is meant for this stage: whether
`attach` reads it, in place of or beside `__metadata__/`, is decided when this phase is
planned.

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
