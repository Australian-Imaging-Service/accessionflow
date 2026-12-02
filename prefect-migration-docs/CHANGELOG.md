# Prefect migration changelog

This file records the changes made under the Prefect migration. The planned changes are
in [`ROADMAP.md`](ROADMAP.md).

Each PR that implements a roadmap item adds an entry here and updates the item's status
in `ROADMAP.md`, in the same PR. Each entry gives its date, its roadmap phase and item,
and its PR.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), with
two sections added:

- **Step API**: every step function added, changed or removed. The flows repository,
  which wraps the steps as Prefect tasks, follows this section to stay in step.
- **Staging layout**: every change to the on-disk staging layout, and whether data
  staged by an earlier version must be drained before upgrading. For operators.

Only the CLI is kept backwards compatible (see principle 11 in the roadmap). Removals
from the Python API are listed under **Removed**. A change to the CLI would break that
contract, so each entry says "CLI unchanged".

## [Unreleased]

### Added

- 2026-12-02, Phase 1d, S4: `collate folder` options for secondary files, which can't
  be labelled on their own: `--secondary-input` (`ACFLOW_SECONDARY_INPUT`, repeatable,
  in folders separate from `INPUT_PATHS`), `--secondary-datatype`
  (`ACFLOW_SECONDARY_DATATYPE`), `--secondary-glob` (`ACFLOW_SECONDARY_GLOB`),
  `--secondary-id-pattern` (`ACFLOW_SECONDARY_ID_PATTERN`),
  `--secondary-spaces-to-underscores` (`ACFLOW_SECONDARY_SPACES_TO_UNDERSCORES`),
  `--secondary-runs-dir` (`ACFLOW_SECONDARY_RUNS_DIR`, by default
  `OUTPUT_DIR/__secondary_runs__`) and `--secondary-label` (`ACFLOW_SECONDARY_LABEL`,
  by default `secondary`).
- 2026-12-01, Phase 1c, P3: `collate folder --metadata-store` (`ACFLOW_METADATA_STORE`),
  the directory a metadata-only copy of each accession delivered to OUTPUT_DIR is kept
  in, by default `OUTPUT_DIR/__metadata_store__` (see Staging layout).
- 2026-11-26, Phase 1, CLI: `collate folder` labels the accessions it collates, for the
  data store given by the new `--store` option (`ACFLOW_STORE`, by default `xnat`,
  one of the installed stores). New options:
  - **Each installed store's label options**, with the same names and environment
    variables as `label <store>`: XNAT's `--project`, `--subject`, `--session`,
    `--scan` and `--constant-project-id`, and the folder store's `--level`,
    `--constant-label` and `--folder-acquisition`. The folder store's acquisition
    option is `--acquisition` in `label folder`, but in `collate folder` that is the
    acquisition ID, so there it is named after its store
    (`ACFLOW_FOLDER_ACQUISITION`). The options of the chosen store default to the
    store's defaults. An option of another store given on the command line is an
    error; from the environment, which other stages share, it is ignored.
  - `--primary-label` (`ACFLOW_PRIMARY_LABEL`, by default `combined`), the suffix of
    the combined accessions' names.
  - `--runs-dir`, `--working-dir`, `--unprocessed-dir` and `--error-dir`
    (`ACFLOW_RUNS_DIR`, `ACFLOW_WORKING_DIR`, `ACFLOW_UNPROCESSED_DIR` and
    `ACFLOW_ERROR_DIR`), by default `__runs__`, `__processing__`, `__unprocessed__`
    and `__error__` in OUTPUT_DIR.
  - **Code:** `accessionflow/cli/label_options.py` (`store_label_options`,
    `resolve_label_options`, `StoreLabelOption`, `LabelOptions`), which `label <store>`
    now builds its options with, unchanged; the step `list_source_roots`; and the
    constants `RUNS_NAME_DEFAULT`, `UNPROCESSED_NAME_DEFAULT` and `ERROR_NAME_DEFAULT`.
  - **Tests:** the CLI contract snapshot, `cli/tests/test_cli_contract.py` with
    `cli/tests/snapshots/cli_contract.json`, taken before the change, of
    `collate folder`, `collate orthanc`, `label xnat` and `label folder`; and
    `sources/folder/tests/test_collate_cli.py`. PR: pending.

- 2026-11-26, Phase 1, option converters, `accessionflow/helpers/arg_types.py`:
  `collation_map_from(specs)` and `conversion_map_from(converts)`, which turn the values
  of `--collate-resources` (`CollationSpec`) and `--convert` (`Convert`) into the
  `collation_map` and `conversion_map` API arguments. A datatype given twice keeps its
  last entry, as before. Tests in `helpers/tests/test_arg_types.py`. PR: pending.
- 2026-11-26, Phase 1, Combine: the accession combiner, in
  `accessionflow/api/collate/combine.py` and `api/collate/composites.py`.
  `combine_run_accessions` takes each session whose run accessions (`<labels>_<run_uid>`,
  delivered by `collate_files`) have had no new one for a quiet period, and combines
  them into one accession, `<labels>_<primary_label>`, in the output directory.
  - **Steps:** `check_primary_label`, `list_run_accessions`, `select_quiet_groups`,
    `combine_accessions`, `deliver_combined`, `remove_run_accessions` and
    `abandon_group`, with the record `RunAccessionGroup`.
  - **Merging:** resource clashes follow `on_resource_clash`, and conflicting own
    metadata, fields or store types are errors.
  - **Existing accession:** one already in the output directory is never changed; the
    group goes to `<error_dir>/<labels>_<run_uid>/`, unless it is the group's own,
    delivered by a crashed attempt.
  - **Tests:** `api/tests/collate/test_combine.py`.

  Nothing calls it yet. The CLI step runs it from `collate folder`. CLI unchanged. PR:
  pending.
- 2026-11-26, Phase 1, composites step C5, tests only: the regression net for removing
  `Accession.from_paths` and the old folder `collate()`.
  - `api/tests/collate/from_paths_port.py`: `collect_like_from_paths`, which takes
    `from_paths`' arguments and runs `list_input_files`, `claim_input_files` and
    `collect_accessions`.
  - The 16 tests in `model/tests/test_accession.py` and `api/tests/test_collate.py`
    that called `Accession.from_paths` take a `collect` fixture, parametrized over
    `from_paths` and the steps, and keep their assertions. Both paths pass all of
    them.
  - `sources/folder/tests/test_collate_files.py`: `collate_files` counterparts of the
    six DICOM tests of the old `collate()` (labelled delivery and names, reloading,
    accession tables, conversion to zip, the hard-link warning, hashing once). The
    roadmap maps every old `collate()` test to its counterpart.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, composites step C4, `sources/folder/api/collate_api.py`:
  `collate_files`, the folder source's whole run on the collate steps, built alongside
  today's `collate()`, which the CLI still runs.
  - It checks the arguments before changing anything (`check_datatypes`,
    `plan_recursion`, `load_metadata_tables`, `merge_path_metadata`).
  - It makes the run UID and build directory, claims the given files, and runs
    `collect_accessions` and `deliver_accessions`.
  - It moves the files that weren't delivered to `<unprocessed_dir>/<run_uid>/`
    (`finish_claim`), or, if a step raises, the whole claim to `<error_dir>/<run_uid>/`
    (`abandon_claim`), including a claim that raised partway.
  - It returns the error messages without logging them, as the CLI step will do with
    `log_stage_summary`.

  Its ID-spec parameters take the steps' names (`accession_uid_field`,
  `acquisition_id_field`, `resource_field`). Tests in
  `sources/folder/tests/test_collate_files.py`, including the end-to-end race test.
  Nothing calls it yet. CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, composites step C3, `accessionflow/api/collate/composites.py`:
  `deliver_accessions`. It runs `warn_if_hardlinks_unavailable` once, then
  `assign_labels` and `move_to_target` on each accession, through
  `for_each_accession`. It returns the accessions that failed with their error
  messages, ready for `finish_claim`. An accession that can't be labelled
  (`LabelsNotAssignedError`) or saved is skipped, and its files stay in the run
  directory. With `raise_errors`, the first failure is raised. Tests in
  `api/tests/collate/test_composites.py`. Nothing calls it yet. CLI unchanged. PR:
  pending.
- 2026-11-26, Phase 1, composites step C2, `accessionflow/api/collate/composites.py`:
  `collect_accessions`, which runs steps 7–15 in the order of the steps table and
  returns a `CollectedAccessions` record. The record holds the accessions and the
  file-sets of ignored datatypes, which `finish_claim` records as `ignored`. When a
  claimed file isn't recognised, a note on the `FormatMismatchError` lists the file's
  original path and the run directory. Tests in `api/tests/collate/test_composites.py`.
  Nothing calls it yet. CLI unchanged. PR: pending.
- 2026-11-25, Phase 1, step 17 (the next action "the revised flow"),
  `accessionflow/api/collate/assign.py`: `assign_labels`, which labels each accession
  from its metadata and raises `LabelsNotAssignedError` (new in
  `accessionflow/exceptions.py`) if a label field is missing. With
  `accessionflow/helpers/run_uid.py`: `RUN_UID_RE`, `RUN_UID_SEPARATOR` and
  `split_run_uid`, which recognise the run UID at the end of a directory name. Tests in
  `api/tests/collate/test_assign.py` and `helpers/tests/test_run_uid.py`. CLI
  unchanged. PR: pending.
- 2026-11-24, Phase 0, documents: created `prefect-migration-docs/` with `ROADMAP.md`
  and `CHANGELOG.md`. The roadmap sets out the design principles for step functions,
  the phases of the migration, and the decomposition of the collate stage (core and
  folder source) into step functions. CLI unchanged. PR: pending.
- 2026-11-24, Phase 0, `accessionflow/api/staging.py`: the helpers every stage repeats
  for writing accessions into a staging directory. Tests in
  `accessionflow/api/tests/test_staging.py`. CLI unchanged. PR: pending.
  - `BUILD_NAME_DEFAULT`, moved from `accessionflow/api/collate_api.py`.
  - `prepare_build_dir(output_dir) -> Path` replaces the `output_dir / BUILD_NAME_DEFAULT`
    and `mkdir` lines repeated in the stages and sources.
  - `move_into_place(saved_dir, output_dir, relpath) -> Path` wraps
    `Accession.move_dir`. Collate, label (see the comment at `api/label_api.py:254`),
    deidentify and annotate all build an accession and then move it into place.
  - `for_each_accession(accessions, step, desc, raise_errors, name_of) -> list[str]` is
    the progress loop that every stage repeats: it runs `step` on each accession, and
    either raises or logs the error and collects its message. `name_of` names an
    accession in the messages, by default by its `name` or else its `uid`, so it also
    works on the listings that the later stages iterate over.

  No stage uses `prepare_build_dir`, `move_into_place` or `for_each_accession` yet;
  each starts in its own phase, collate in Phase 1.
- 2026-11-24, Phase 0, `accessionflow/cli/runner.py`: the helpers the CLI commands
  repeat. Tests in `accessionflow/cli/tests/test_runner.py`. CLI unchanged. PR: pending.
  - `run_on_interval(run_once, loop, name, monotonic, sleep)` will replace the
    `while True` … `time.sleep` block repeated in 9 CLI modules: `collate folder`,
    `collate orthanc`, `label`, `attach`, `annotate`, `deidentify`, `package`,
    `store folder` and `store xnat`. It keeps the timings as the first arguments of its
    log message, as `cli/tests/test_loop_interval.py` checks.
  - `check_loop_options(raise_errors, loop)`, moved from `cli/collate_cli.py`. The
    source CLIs import it from here.
  - `log_stage_summary(errors, stage)` logs the "completed with N errors" summary.

  No command uses `run_on_interval` or `log_stage_summary` yet; collate starts in
  Phase 1.

- 2026-11-24, Phase 1, step 0, `accessionflow/api/collate/discover.py`: the new
  `accessionflow.api.collate` package, with `list_input_files`, which lists the files
  to collate from directories and glob patterns, applying `--exclude-path`. It skips
  hidden files and directories, and an exclude pattern that matches a directory
  excludes its contents. Tests in `accessionflow/api/tests/collate/test_discover.py`.
  Nothing calls it yet: the folder `collate` command starts using it once the claim
  steps exist. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 1, `accessionflow/api/collate/classify.py`: with
  `check_datatypes`, which raises if a datatype is both wanted and ignored. Tests in
  `accessionflow/api/tests/collate/test_classify.py`. PR: pending.

- 2026-11-24, Phase 1, step 2, `accessionflow/api/collate/classify.py`:
  `plan_recursion` and its result, `RecursionPlan`, which check the datatypes can be
  used with `--recursive` and work out how the claimed files will be expanded. Tests in
  `accessionflow/api/tests/collate/test_classify.py`. PR: pending.

- 2026-11-24, Phase 1, step 3, `accessionflow/api/collate/claim.py`: with
  `make_run_uid`, which makes a run's UID from the files it collates and the time
  (injectable). Same format as `from_paths` makes today, with the paths hashed in
  sorted order. Tests in `accessionflow/api/tests/collate/test_claim.py`. PR: pending.
- 2026-11-24, Phase 1, step 18, `accessionflow/api/staging.py`: `remove_build_dir`,
  which removes a run's build directory once it is empty, and otherwise leaves it and
  reports what is left. Tests in `accessionflow/api/tests/test_staging.py`. PR:
  pending.

- 2026-11-24, Phase 1, step 5, `accessionflow/api/collate/claim.py`:
  `claim_input_files` and its result, `ClaimedFiles`, which move the files to collate
  into the run's own directory in the processing area, `<processing_dir>/<run_uid>/`,
  so that the rest of the run works on a fixed set of files. Same file system: atomic
  rename. Across file systems: copy, check the source is unchanged, rename into place,
  delete the source. The plan is saved to `claimed.json` first, so a retry with the
  same run UID picks up where it stopped. With the constants `PROCESSING_NAME_DEFAULT`
  and `CLAIMED_MANIFEST`. Tests in `accessionflow/api/tests/collate/test_claim.py`.
  Nothing calls them yet: the folder `collate()` switches to the claim once the
  expand and path-metadata steps exist. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 6, `accessionflow/api/collate/classify.py`:
  `expand_claimed_paths`, which turns the claimed source roots into the paths to
  classify, with the same rules the input directories had (top-level entries, flat
  recursion, or the prune-on-match walk for directory datatypes), and only ever returns
  claimed entries. Tests in `accessionflow/api/tests/collate/test_classify.py`. Nothing
  calls it yet. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 7, `accessionflow/api/collate/classify.py`:
  `classify_paths`, which classifies the expanded paths into file-sets of the wanted
  and ignored datatypes, as `from_paths` does today. Tests in
  `accessionflow/api/tests/collate/test_classify.py`, including the steps so far run
  together. Nothing calls it yet. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 8, `accessionflow/api/collate/classify.py`:
  `disable_metadata_reading`, which stops the files of the `--dont-read-metadata`
  datatypes being read for metadata. Tests in
  `accessionflow/api/tests/collate/test_classify.py`. Nothing calls it yet. CLI
  unchanged. PR: pending.

- 2026-11-24, Phase 1, step 9, `accessionflow/api/collate/classify.py`:
  `drop_ignored_filesets`, which drops the file-sets of the ignored datatypes, keeping
  any that is also a wanted datatype. Tests in
  `accessionflow/api/tests/collate/test_classify.py`, and the steps-so-far test now
  ends with the same file-sets `from_paths` collates. Nothing calls it yet. CLI
  unchanged. PR: pending.

- 2026-11-24, Phase 1, step 10, `accessionflow/api/collate/metadata.py`:
  `apply_path_metadata`, which adds the fields that `--path-metadata` and
  `--path-metadata-regex` extract from each file-set's original path, from before it
  was claimed. Tests in `accessionflow/api/tests/collate/test_metadata.py`. Nothing
  calls it yet. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 11, `accessionflow/api/collate/metadata.py`:
  `tag_fileset_types`, which sets each file-set's `__datatype__` metadata field to the
  name of its type, unless it is already set. Tests in
  `accessionflow/api/tests/collate/test_metadata.py`. Nothing calls it yet. CLI
  unchanged. PR: pending.

- 2026-11-24, Phase 1, steps 3 and 13, `accessionflow/api/collate/metadata.py`:
  `load_metadata_tables`, which reads every metadata table into memory and checks its
  join columns before the claim, and `inject_fileset_tables`, which merges the rows of
  the `fileset` tables into the file-sets. Tests in
  `accessionflow/api/tests/collate/test_metadata.py`, including a table delivered in
  the input directory and claimed with the data. Nothing calls them yet. CLI unchanged.
  PR: pending.

- 2026-11-24, Phase 1, step 14, `accessionflow/api/collate/group.py`:
  `group_into_accessions`, which groups the file-sets into accessions, acquisitions and
  resources, and the helpers it uses, `resource_label_for`, `acquisition_id_for` and
  `clash_hint_for`. Tests in `accessionflow/api/tests/collate/test_group.py`, including
  steps 7–14 together giving the same accessions as two `from_paths` tests. Nothing
  calls them yet. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 15, `accessionflow/api/collate/metadata.py`:
  `inject_accession_tables`, which merges the rows of the accession, acquisition and
  resource metadata tables into the grouped accessions. Tests in
  `accessionflow/api/tests/collate/test_metadata.py`. Nothing calls it yet. CLI
  unchanged. PR: pending.

- 2026-11-24, Phase 1, step 16, `accessionflow/api/collate/save.py`:
  `warn_if_hardlinks_unavailable`, moved from `accessionflow/api/collate_api.py`. Tests
  in `accessionflow/api/tests/collate/test_save.py`. CLI unchanged: the folder
  `collate()` logs the same warning. PR: pending.

- 2026-11-24, Phase 1, step 17, `accessionflow/api/collate/save.py`:
  `stage_accession`, the per-accession unit, which saves an accession into the build
  directory (`save_to_build_dir`), moves it into place, and deletes its claimed files
  (`remove_claimed_files`), with a marker that makes a retry after a failed delete
  skip the save and the move. Tests in `accessionflow/api/tests/collate/test_save.py`.
  Nothing calls them yet. CLI unchanged. PR: pending.

- 2026-11-24, Phase 1, step 18, `accessionflow/api/collate/claim.py`: `finish_claim`,
  which removes a run's directory from the processing area once its accessions are
  staged, or keeps it with its plan and reports the files left in it. With
  `accessionflow.api.staging.prune_empty_dirs`, taken out of `remove_build_dir`. Tests
  in `accessionflow/api/tests/collate/test_claim.py`, including every step run end to
  end from claim to `finish_claim`. Nothing calls it yet. CLI unchanged. PR: pending.

### Changed

- 2026-12-02, Phase 1d, S6, documents: `docs/source/sources/folder.rst` has a new
  "Secondary files" section: how `collate folder --secondary-*` matches secondary files
  to the copies in the metadata store, waits for files no copy matches yet, combines
  them into `<name>_<secondary-label>` and removes the copy, with an example, its
  limits, and "Moving from `attach`", a table of `attach`'s arguments and the options
  that replace them; its layout shows `__secondary_runs__/` and
  `<name>_secondary/`. `docs/source/stages/attach.rst` is a short deprecation page,
  moved from Stages to Reference. `index.rst`, `concepts.rst` (which no longer says
  `--unlink-source` removes `collate folder`'s input one by one: it is deprecated and
  the files are always moved), `stages/index.rst`, `stages/label.rst` and `README.md` no
  longer list `attach` as a stage. The API reference documents
  `collate_secondary_accession_run` and `combine_secondary_accession_runs`. The
  diagrams no longer have an `attach` stage: `docs/diagram-dev/generate_diagrams.py`
  drops it (collate now "Group primary and secondary files"; the reorder example moves
  `annotate`; the overview and stage-by-stage widths follow the number of stages) and
  the SVGs are regenerated. Phase 1d is done, and its record moved here from
  `ROADMAP.md`. CLI unchanged.
- 2026-12-02, Phase 1d, S4: with `--secondary-input`, each loop of `collate folder`
  also collates secondary files after the primary combine: each is matched to a copy
  in the metadata store by `--secondary-glob` and `--secondary-id-pattern`, and the
  secondary accession runs of an accession quiet for `--wait-period` are combined into
  `<name>_<secondary-label>` in OUTPUT_DIR, and its copy removed from the store. A file
  no copy matches stays in the input for a later run. Without `--secondary-input`,
  nothing changes.
- 2026-12-01, documents, `ROADMAP.md` only: adds Phase 1d, "Secondary accessions"
  (steps S1–S6), the next step before Phase 2. Secondary files, which can't be labelled
  on their own (e.g. raw PET list-mode files), are matched to the skeletons in the
  metadata store with `attach`'s logic by a secondary accession run collator
  (`collate_secondary_accession_run`), and a secondary combiner
  (`combine_secondary_accession_runs`) delivers `<name>_<secondary_label>` and removes
  the session's copy in the store. Both run from `collate folder`, with new options.
  Phase 4 (Attach) is absorbed by it, and the phase table, the pipeline line and
  Phase 2's export bullet follow. PR: pending.
- 2026-12-01, Phase 1c, P4, documents: `docs/source/sources/folder.rst` ("Accession runs
  and combining") describes the metadata store: what a copy holds, how it is named and
  replaced, that the later stages skip it, and that `attach` doesn't read it yet; and
  that an accession whose metadata couldn't be stored has its accession runs moved to
  `--error-dir`. `concepts.rst` names the store's copies, and links the `keep-metadata`
  skeleton to it. The API reference documents `Accession.unlink` and
  `Accession.copy_metadata_skeleton`. In `ROADMAP.md`, Phase 3's outline names
  `combine_primary_accession_api`. Phase 1c is done, and its record moved here from
  `ROADMAP.md`. CLI unchanged.
- 2026-12-01, Phase 1c, P3: each combine of `collate folder` also keeps a metadata-only
  copy of each accession it delivers in the metadata store (`--metadata-store`), for
  attaching secondary files later. If the copy can't be stored, the accession's
  accession runs are moved to the error directory, as for any other failure of the
  combine, and the accession stays delivered.
- 2026-12-01, documents, `ROADMAP.md` only: adds Phase 1c, "Primary accessions and the
  metadata store" (steps P1–P4), the next step before Phase 2: the folder collate entry
  becomes `collate_primary_accession_run.py::collate_primary_accession_run`, the
  combine entry `combine_primary_accession_api.py::combine_primary_accession_runs`, and
  combining keeps a metadata-only skeleton of each combined accession in a required
  metadata store (`--metadata-store`, by default `OUTPUT_DIR/__metadata_store__`), for
  `attach` (Phase 4). PR: pending.
- 2026-12-01, Phase 1b, A5, documents: `docs/source/sources/folder.rst` has a new
  section, "Accession runs and combining": a run claims the files into
  `--working-dir`, delivers accession runs `<name>_<run-uid>` to `--runs-dir`, and the
  accession runs of each session quiet for `--wait-period` are combined into
  `<name>_<primary-label>`; what goes to `--unprocessed-dir` and `--error-dir`; and the
  two Python entries. `concepts.rst` links to it, and the API reference's "Sources"
  section is now "Collate", with the two entries. This took over a Phase 10 item. Phase
  1b is done, and its record moved here from `ROADMAP.md`. CLI unchanged. PR: pending.
- 2026-12-01, Phase 1b, A2: the help of `collate folder` and the user docs say
  "accession run" for what a collate run delivers, in place of "run accession", and
  "accession-runs directory". No option changed: the `__runs__` directory,
  `--runs-dir` and `ACFLOW_RUNS_DIR` keep their names. CLI unchanged. PR: pending.
- 2026-12-01, documents, `ROADMAP.md` only: adds Phase 1b, "Accession runs and the
  combine API" (steps A1–A5), the next step before Phase 2: the folder
  `collate_api.py` becomes `collate_accession_run.py`; "run accessions" become
  "accession runs" in the code; the combine steps become `Step` classes; and the
  combiner gets its own API entry, `accessionflow/api/combine_accession_api.py`. PR:
  pending.
- 2026-11-30, Phase 1, Store-neutral labels, N6, documents: the user docs describe
  store-neutral labels and hashed names. `concepts.rst` has the new staging names, a
  "Finding an accession by its labels" section (grep or jq over `__labels__`, or
  `staged_name`, and the limit of an unkeyed hash), and a rewritten "Labels and data
  stores". `stages/label.rst` presents `label xnat` as the label stage for any store,
  only needed for sources that don't label, and `label folder` as deprecated. The
  folder source and store, XNAT store, store index and deidentify pages are updated.
  The quick start collates the sample with `--constant-project-id QUICKSTART --session
  StudyInstanceUID` (it has no `StudyComments` or `AccessionNumber`), copying it first
  since collate consumes its input, and stores the staged accession in a folder store
  and XNAT with no label step; its output was checked by running it. The README's
  example likewise. Phase 1 is done. CLI unchanged. PR: pending.
- 2026-11-30, Phase 1, Store-neutral labels, N5: a staged accession is named by a hash
  of its labels, `<name>[_<suffix>]`: the first 16 hex characters of the SHA-256 of
  `<project>.<subject>.<session>`, so its subject and session, often personal health
  information, are in no directory name or log line. The accessions of one session
  share the name, so the combiner groups them as before, and refuses a group whose
  labels differ (a hash collision). The labels are read from the saved metadata only.
  Log and error messages name an accession by its hashed name, as do the paths of its
  acquisitions and resources (`Accession.path`). `upload` / `store xnat` tells a
  staged accession from a session-only directory (one named by an existing XNAT
  session's label) by the name's shape, not by a '.' in it. CLI unchanged. Tests:
  `helpers/tests/test_run_uid.py`, `model/tests/test_labels.py`, the collision test
  in `api/tests/collate/test_combine.py`, the session-only test in
  `stores/xnat/tests/test_naming.py`, and the many tests that now build staged
  directories with `model/tests/staged.py`. PR: pending.
- 2026-11-30, Phase 1, Store-neutral labels, N4: the model has fixed levels.
  `Accession.label` labels with project, subject and session only, and refuses other
  levels; an accession labelled with other levels by an earlier version still loads.
  Deidentify selects recipes by the accession's `project` label, not its first label,
  and refuses an accession without one (unverified until Phase 7: deidentify tests are
  left out of every run until then). The label commands are built from options each
  store declares (`label_command`), not from the store's configuration. CLI contract
  unchanged. Tests: `model/tests/test_labels.py`,
  `cli/tests/test_store_commands.py`, and the updated store, label and collate tests.
  PR: pending.
- 2026-11-30, Phase 1, Store-neutral labels, N3: `label folder` labels each accession
  with a project, subject and session made from its `--level`s: the first level is the
  project, the last the session, and the ones in between, joined by `-`, the subject
  (with one level, it is all three; with two, the subject is the session). The labels
  of the levels are kept in its metadata, `__store_levels__`, which `store folder` and
  `check-store folder` build the folders from, so the folder hierarchy is as before.
  Deidentify still selects recipes by the first level, now the project, and keeps
  `__store_levels__` through any `--metadata-allowlist`. `label xnat` is unchanged. CLI
  contract unchanged. Tests: the store-levels tests in `api/tests/test_label.py`,
  `cli/tests/test_store_commands.py`, `stores/folder/tests/test_folder_store.py` and
  `helpers/tests/test_metadata.py`. PR: pending.
- 2026-11-28, Phase 1, Store-neutral labels, N2: each store names an accession with
  one naming step, from its labels, run first for each accession by both `store` and
  `check-store`, so the two always agree. The stores no longer refuse an accession by
  the store it was labelled for (`store_type`):
  - `upload` / `store xnat` and `check-upload` refuse an accession whose labels aren't
    project, subject and session, e.g. one labelled by `label folder --level site ...`
    ("... not XNAT's project, subject and session. Label it with 'label xnat'").
  - `store folder` and `check-store folder` store an accession labelled for XNAT under
    `<root>/<project>/<subject>/<session>`, and refuse a label that isn't a valid
    folder name (empty, `.`, `..`, or holding `/` or `\`) rather than escape it.

  Tests: `stores/xnat/tests/test_naming.py`, and the naming tests in
  `stores/folder/tests/test_folder_store.py` and
  `stores/xnat/tests/test_upload_cache_invalidation.py`. CLI unchanged. PR: pending.
- 2026-11-27, Phase 1, Store-neutral labels, N1: `collate folder` labels every
  accession with a project, subject and session, whatever store it is going to, with
  fixed options named, defaulted and read from the environment as in `label xnat`:
  `--project` (`ACFLOW_PROJECT`, by default `StudyComments`), `--subject`
  (`ACFLOW_SUBJECT`, `PatientID`), `--session` (`ACFLOW_SESSION`, `AccessionNumber`),
  `--scan` (`ACFLOW_SCAN`, `SeriesDescription`) and `--constant-project-id`
  (`ACFLOW_CONSTANT_PROJECT_ID`). The accessions it stages no longer record a store
  type, and the combiner no longer compares them; the stores already accept an
  accession without one. `ACFLOW_STORE`, `ACFLOW_LEVELS` and the other folder-store
  variables in the environment are ignored by `collate folder`. The CLI contract is
  kept: no released parameter changed (`cli/tests/test_cli_contract.py`'s `ADDED`
  shrinks). Tests: `sources/folder/tests/test_collate_cli.py`. PR: pending.
- 2026-11-27, documents, `ROADMAP.md` only: in "Store-neutral labels", a staged
  accession's name becomes a hash of its labels, `<hash>_<run_uid>` or
  `<hash>_<primary_label>`: the first 16 hex characters of the SHA-256 of
  `<project>.<subject>.<session>`. The subject and session can be personal health
  information, which the name no longer shows; the accessions of one session still
  share a name. The labels are read from the saved metadata only. A new step, N5
  ("Staged names are hashes"), does this; the docs step becomes N6. Records the limit
  that an unkeyed hash of guessable IDs can be reversed. PR: pending.
- 2026-11-27, Phase 1, constant labels as metadata: a constant label, e.g.
  `--constant-label project=P` or XNAT's `--constant-project-id`, is now written to
  the accession's metadata as a field named after its level (`project`), and the level
  is labelled from that field. Before, the label was used in place of the metadata, so
  the directory name `P.<subject>.<session>_<run_uid>` had no matching value in the
  saved metadata. The field read from the files for that level (e.g. `StudyComments`)
  is kept as it was. A constant label overrides a field of the same name from the
  paths or a file-set table; one that is also a column of an accession, acquisition or
  resource table is rejected before the claim. Tests:
  `test_constant_labels_are_saved_in_the_metadata` in
  `sources/folder/tests/test_collate.py`, and the constant tests in
  `api/tests/collate/test_assign.py`, `test_metadata.py` and `test_composites.py`. CLI
  unchanged. PR: pending.
- 2026-11-27, Phase 1, step clean-up: the folder `collate` and `combine_run_accessions`
  clean up through a `contextlib.ExitStack`, on which each step's `clean_up` is
  registered as the step acts (see Step API), in place of their `try`/`except`/
  `finally` handlers. The stack runs the clean-ups in reverse order, with the run's
  error. Behaviour is unchanged: a run that raises, including in the claim part way,
  has its claim moved to the error directory; an interrupt leaves it in the working
  directory; and the build directory is removed either way. A clean-up that raises no
  longer stops the ones after it. Tests: the clean-up tests in `api/tests/test_step.py`
  and `api/tests/collate/test_claim.py`, and
  `test_interrupt_leaves_the_claim_in_place` in `sources/folder/tests/test_collate.py`.
  CLI unchanged. PR: pending.
- 2026-11-27, Phase 1, step classes: the steps of a collate run are classes on the new
  base class `accessionflow.api.step.Step`, made with their configuration, which
  `check_configuration()` checks, and run with `act(...)`, which never checks it (see
  Step API). The folder `collate` makes its eight steps, checks every one, and then
  runs them, so a bad configuration in any step fails before anything is created. Its
  signature is unchanged. Two changes in behaviour:
  - Constant labels that aren't label levels now fail the run in
    `MoveAccessions.check_configuration`, before the claim. Before, each accession
    failed with the error as it was labelled.
  - Empty `label_fields` fail the same way.

  Tests: `api/tests/test_step.py`, the configuration tests in
  `api/tests/collate/test_composites.py`, and
  `test_bad_configuration_fails_before_anything_is_created` in
  `sources/folder/tests/test_collate.py`. The tests of the eight functions call the
  steps. CLI unchanged. PR: pending.
- 2026-11-26, documents, `ROADMAP.md` only: adds the Phase 1 section "Store-neutral
  labels" (steps N1–N5), the next step of Phase 1, before Phase 2. Collate will label
  every accession with project, subject and session only, with no `--store` and no
  `store_type`, and each store will build its own naming from the labels and the
  metadata at the start of the store stage. The `--store` and per-store label options
  that the CLI step added to `collate folder` are to be removed in N1, before they are
  released. Phase 1 is in progress again. No code changes. PR: pending.
- 2026-11-26, Phase 1, tests follow-up:
  - The help of the `collate` group no longer says the accessions are "ready to be
    labelled": `collate folder` labels them, and the accessions of other sources are
    labelled by `label`. `docs/source/sources/index.rst` and
    `docs/source/sources/folder.rst` say the same, and `folder.rst` no longer suggests
    `--unlink-source all`, which has no effect. Its full update is left to Phase 10.
  - `real-tests/`: the USyd scripts, which had all stopped importing
    (`accessionflow.utils.show_cli_trace` and the `sort` and `transfer` commands were
    removed), run again:
    - `usyd_stage.py` runs `collate folder` in place of `sort`, with the same
      datatypes, ID fields and labels (`--project PatientComments`, `--subject
      PatientID`, `--session AccessionNumber`) as options. It collates `INBOX/`, a
      hard-linked copy of the export, since collate consumes its input, and
      `USYD_TBP_DIR` points it at another copy. Checked on a dummy PET DICOM export,
      run twice.
    - `usyd_upload.py` and `usyd_check_upload.py` define `show_cli_trace`, and
      `usyd_upload.py` drops `ACFLOW_DELETE` and `ACFLOW_CLEANUP_OLDER_THAN`, which
      no option reads. They need the XNAT server and the S3 bucket, so they weren't
      run.
    - `usyd_transfer.py` is deleted: the `transfer` command was removed before
      Phase 1, and nothing replaces it. `usyd_stage.py` says to copy the staged
      accessions to the bucket instead.

  `collate folder`'s parameters are unchanged. PR: pending.
- 2026-11-26, Phase 1, tests, `real-tests/`: `uq_acemid_collate.py` gives
  `collate folder` the label options (`--subject SubjectID`, `--session
  "{SubjectID}_{CaptureDate:%Y%m%d}"`, `--constant-project-id ACEMID`), since collate
  now labels for XNAT, whose default fields the export doesn't have. Collate consumes
  its input, so each run collates `inbox/`, a hard-linked copy of `input/`, and
  `input/` is left as it is. `UQ_ACEMID_DIR` points it at another copy of the export,
  and it prints the traceback of a failed run. `uq_acemid_label.py` is deleted:
  `collate folder` gives the labels it gave, and it no longer imported
  (`accessionflow.cli.label_cmd` became `label <store>`). Checked on a small tree of
  one image and its table, run twice. Tests: the filtered full suite after the CLI
  and removals steps gave 1078 passed, 101 deselected, in 9 minutes. The 101 are the
  XNAT server and deidentify tests, left for Phase 7. CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, removals, `sources/folder/api/collate_api.py`: `collate_files`
  is renamed `collate` (`accessionflow.sources.folder.api.collate`), and takes the old
  `collate()`'s place. Tests:
  - The tests that ran on both `from_paths` and the steps (C5) run on the steps, in
    `api/tests/collate/test_collect.py`, with the helper `collect_files`
    (`api/tests/collate/collect.py`, which was `from_paths_port.py`). The
    `test_from_paths_*` tests are named `test_collect_*`.
  - `api/tests/test_collate.py` is deleted: C5 recorded each of its old `collate()`
    tests' counterparts. `test_recursive_collect_prunes_on_match` is deleted (ported
    as `test_expand_recursion_prunes_on_directory_datatypes`), and
    `test_datatype_resource_label` moved to `api/tests/collate/test_group.py`.
  - `api/tests/test_label.py`, `api/tests/test_load_ignores_hidden_entries.py` and
    `model/tests/test_load_duplicate_scan_id.py` stage their input with
    `stage_unlabelled` (`api/tests/collate/collect.py`), which saves unlabelled
    accessions as the old `collate()` did, and keep their assertions.
  - `sources/folder/tests/test_collate_files.py` is renamed
    `sources/folder/tests/test_collate.py`.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, CLI, `accessionflow/api/collate/combine.py`:
  `combine_accessions` uses the metadata of the run accessions' resources as collate
  saved it, and no longer reads their files again. A loaded resource's `Metadata`
  merges the file's own fields over the saved ones on first access, which added the
  fields that `--dont-read-metadata` left out, and could replace a saved value (e.g.
  from the path) with the file's. Found by
  `cli/tests/test_cli.py::test_collate_dont_read_metadata[False]`. Test
  `test_combine_accessions_keeps_the_metadata_collate_saved` in
  `api/tests/collate/test_combine.py`. Other stages that load an accession (e.g.
  `label`) still read the files again, as before. PR: pending.
- 2026-11-26, Phase 1, CLI: `collate folder` runs on the collate steps:
  `list_input_files`, `list_source_roots`, `collate_files`, which delivers labelled run
  accessions to the run-accessions directory, and `combine_run_accessions`, which
  delivers the combined accessions to OUTPUT_DIR. It loops with
  `accessionflow.cli.runner.run_on_interval` and logs with `log_stage_summary`. Its
  existing arguments, options and environment variables are unchanged (the snapshot
  test checks them), except for the help of `--wait-period` and `--unlink-source`.
  `collate orthanc` is unchanged until Phase 3. These are changes in behaviour, for
  `MIGRATING.md` in Phase 10:
  - **Collate labels the accessions.** With no options, it labels for XNAT with
    XNAT's default fields (`StudyComments`, `PatientID`, `AccessionNumber` and
    `SeriesDescription`). A run whose data lacks them needs the label options given to
    `collate folder` as well as to `label`. An accession whose label fields are
    missing isn't delivered: it is reported as an error and its files go to the
    unprocessed directory. Before, `label` saved it under `__invalid__`.
  - **OUTPUT_DIR holds the combined accessions**, named `<labels>_combined` (see
    `--primary-label`). Before, it held unlabelled accessions named `_.<uid>`.
    `label` still accepts them, and relabels them.
  - **`--wait-period` is now the combiner's quiet period.** The files are collated on
    every run, into run accessions, whether or not more are still arriving. An
    accession is combined and delivered to OUTPUT_DIR once it has had no new run
    accession for `--wait-period`. Before, collate skipped an accession whose files had
    changed within the period.
  - **Collated files are always moved out of the input directory**, whether or not
    `--unlink-source` is given. `--unlink-source` is deprecated, has no effect, and
    logs a warning.
  - **Files that weren't recognised or were ignored** used to stay in the input
    directory. They are moved into the processing area too, and then to the
    unprocessed directory.
  - **`--metadata-table` files in an input directory are no longer collated.** They are
    left in place, and no longer need `--allow-unrecognised`.
  - **Hidden files and directories are never collated.** They are left in the input
    directory.
  - **With `--recursive`, an `--exclude-path` pattern that matches a directory excludes
    everything in it**, as it already did without `--recursive`.
  - **Tests:** `cli/tests/test_cli.py::test_stage_wait_period` is rewritten to check
    that the run accession is delivered at once and the combined accession only after
    the wait period (an hour, which collating its large fixture can't use up, with the
    combiner's clock moved on). `test_label_missing_id_field_collects_error` became
    `test_collate_missing_label_field_collects_error`.
    `test_sort_orthanc_collate_resources` gives each of its two runs its own copy of
    the input, which collating consumes. The collate runs in `test_cli.py` give the
    label options. The XNAT server and deidentification tests
    there (`test_stage_and_upload`, `test_deidentify_cli_dicom*`) look for
    `<labels>_combined` directories and reid files, but aren't run until Phase 7.
    `cli/tests/test_loop_interval.py` patches `collate_files`, and
    `accessionflow.cli.runner.logger` too. PR: pending.

- 2026-11-26, Phase 1, option converters: `collate folder`
  (`sources/folder/cli/collate_cli.py`) and `collate orthanc`
  (`sources/orthanc/cli/collate_cli.py`) build their `collation_map` and
  `conversion_map` with `collation_map_from` and `conversion_map_from` instead of
  inline dict comprehensions, giving the same values. CLI unchanged. PR: pending.
- 2026-11-26, documents: the roadmap's finished Phase 1 sections moved to the Step API
  section: the Combine design, as "Phase 1 combine", and the steps' run-order table,
  into "Phase 1 collate steps". The roadmap keeps short pointers. No code changes. PR:
  pending.
- 2026-11-26, Phase 1, Combine:
  - **Names that end in a primary label** (`<labels>_<primary_label>`) are read with
    the labels saved in the accession's metadata (`__labels__`), as the name alone
    can't tell the primary label from a label with `_` in it.
    - `helpers/run_uid.py` gains `PRIMARY_LABEL_RE`, `split_name_suffix` and
      `run_uid_time`.
    - `Accession._labels_from_dirname` uses `split_name_suffix`.
    - `SessionListing.ids` returns the saved labels when there are any (new
      `saved_labels`). The S3 listing downloads its metadata once and keeps it, for
      both `saved_labels` and `grouping_uid`.
  - **`Accession.staging_dirname`** now joins any suffix that is a valid primary label
    with `_`, not only a run UID. A suffix like `abc123`, which used to give
    `a.b.c.d.abc123`, now gives `a.b.c.d_abc123`. Both load, because the saved labels
    are used.
  - **`create_run_directory`** (was the folder source's `_create_run_directory`) is in
    `api/collate/claim.py`, shared by `collate_files` and the combiner. With it,
    `RUN_UID_ATTEMPTS` and `write_error_record`, which `abandon_claim` now uses.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, `accessionflow/api/collate/composites.py`: the composites are
  restructured, one per stage of a run, following the groups of the step reference.
  - `build_filesets` (steps 7–9) runs `expand_claimed_paths`, `classify_paths` and
    `drop_ignored_filesets`. It returns a `ClassifiedFilesets(filesets, ignored)`
    record, and keeps the original-path note on `FormatMismatchError`.
  - `apply_fileset_metadata` (steps 10–13) runs `disable_metadata_reading`,
    `apply_path_metadata`, `tag_fileset_types` and `inject_fileset_tables`.
  - `build_accessions` (steps 14–15) runs `group_into_accessions` and
    `inject_accession_tables`.
  - `move_accessions` (steps 16–18) is `deliver_accessions`, renamed.
  - `drop_ignored_filesets` now runs before `disable_metadata_reading`, so they are
    steps 9 and 10. Disabling only sets a flag, so results don't change.
  - Removed: `collect_accessions`, `CollectedAccessions` and `deliver_accessions`.
    `collate_files` and `api/tests/collate/from_paths_port.py` call the four
    composites.
  - Tests: `api/tests/collate/test_composites.py` chains the first three where it
    called `collect_accessions`, with its assertions unchanged. The `deliver_*` tests
    are renamed `test_move_accessions_*`, and there is a new test for each of the
    first three composites on its own. The race test in `test_collate_files.py`
    patches `build_filesets`.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1: `merge_path_metadata` moves from the folder source into the core
  collate API, so the core no longer depends on a source for it.
  - `merge_path_metadata` is now in `accessionflow/api/collate/metadata.py`, and is
    exported from `accessionflow.api.collate`.
  - The pattern parser, `path_metadata_pattern_to_regex` (with `_PATTERN_TOKEN_RE`), is
    in a new `accessionflow/helpers/path_pattern.py`.
  - Both are removed from `sources/folder/api/collate_api.py`, and
    `path_metadata_pattern_to_regex` from `accessionflow.sources.folder.api`. The folder
    `collate()` and `collate_files` import `merge_path_metadata` from the core.
  - The code is unchanged. Its tests move from the deleted
    `sources/folder/tests/test_collate_api.py` to `helpers/tests/test_path_pattern.py`
    and `api/tests/collate/test_metadata.py`, with the same assertions.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1 design, `ROADMAP.md` only: collate is split into two parts.
  - **Collate runs** deliver run accessions, `<labels>_<run_uid>` (`collate_files`,
    done).
  - **A new accession combiner** (the Combine section, planned) waits until a
    project.subject.session has had no new run accession for a quiet period. It then
    combines them into one accession, `<labels>_<primary_label>`, in the output
    directory. `primary_label` is a parameter.
  - **Clashes** use the `on_resource_clash` policies.
  - **`collate folder`** runs the combiner after each collate run, with run accessions
    in a run-accessions directory (proposed `<output_dir>/__runs__`).
  - **`--wait-period`** becomes the combiner's quiet period, so it is no longer
    deprecated.
  - **Open questions:** the one on where the completeness check lives is answered.
    Added: concurrent combiners, an existing combined accession, and how
    `primary_label` is chosen.

  No code changes. PR: pending.
- 2026-11-26, documents: the Composites section of `ROADMAP.md` (C1–C5) and its two
  finished test items (the race test and the ported tests) moved to the Step API
  section, as "Phase 1 composites". No code changes. PR: pending.
- 2026-11-26, Phase 1, composites step C4:
  - `expand_claimed_paths` (`api/collate/classify.py`): with `--recursive`, a
    directory that matches an ignored directory format (e.g. `DirectoryOf[Csv]`) is
    yielded whole instead of skipped. It is classified and then dropped as ignored, so
    `collect_accessions` returns it in `ignored` and `finish_claim` records its files
    as `ignored`, where it recorded them as `unrecognised`. The accessions don't change.
    Tests updated in `test_classify.py` and `test_composites.py`.
  - The folder `collate()` makes its run UID and build directory with
    `_create_run_directory(output_dir)`, shared with `collate_files`. No change in behaviour.

  CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, composites step C3, tests only:
  `test_steps_end_to_end_with_a_leftover` moved from `api/tests/collate/test_claim.py`
  to `test_composites.py` as `test_deliver_one_of_each_case`. It now runs on
  `collect_accessions` and `deliver_accessions`, and keeps its assertions on
  `finish_claim`. CLI unchanged. PR: pending.
- 2026-11-26, Phase 1, composites step C2, tests only: the tests that chained steps 7–14
  by hand (`test_steps_7_to_14_like_from_paths_datatype_field` and `..._recursive` in
  `test_group.py`, and `test_steps_7_to_11_together` in `test_metadata.py`) moved to
  `api/tests/collate/test_composites.py`. They now call `collect_accessions` and keep
  their assertions. CLI unchanged. PR: pending.
- 2026-11-25, Phase 1, composites step C1: `accessionflow.api.staging.for_each_accession`
  returns `list[tuple[T, str]]`, each accession the step failed on with its error
  message (traceback included), instead of the messages alone, so that the failed
  accessions can be passed to `finish_claim`. The messages are unchanged, and are what
  `log_stage_summary` is given. Tests in `api/tests/test_staging.py`. Nothing outside
  its tests used it. CLI unchanged. PR: pending.
- 2026-11-25, Phase 1 design, `ROADMAP.md` only: the Composites section is planned as
  five steps: C1, `for_each_accession` returns the failed items with their errors; C2,
  `collect_accessions` (steps 7–15), returning the accessions and the ignored
  file-sets; C3, `deliver_accessions` (steps 16–18); C4, the folder composite
  `collate_files`, built alongside today's `collate()` until the CLI moves onto it; and
  C5, porting the `from_paths` tests. No code changes. PR: pending.
- 2026-11-25, Phase 1 (the next action "the revised flow"):
  - `move_to_target` (step 18) replaces `stage_accession`: it delivers a labelled
    accession to `<output_dir>/<labels>_<run_uid>/`. `finish_claim` and
    `remove_build_dir` become steps 19 and 20.
  - `Accession.staging_dirname` joins a recognisable run UID with `_` instead of `.`,
    so every stage that saves a labelled accession (label, deidentify, annotate,
    package) names it `<labels>_<run_uid>`. A run UID that isn't recognisable keeps
    `.`. `Accession._labels_from_dirname` and `SessionListing.ids` find the run UID by
    its whole pattern at the end of the name, and still read `<labels>.<run_uid>` and
    the legacy `-`-delimited names.
  - `claim_input_files` takes `working_dir`, renamed from `processing_dir`.

  Tests in `api/tests/collate/test_save.py`, `api/tests/collate/test_claim.py` and
  `model/tests/test_labels.py`. CLI options unchanged; labelled output directories are
  named `<labels>_<run_uid>` instead of `<labels>.<run_uid>`. PR: pending.
- 2026-11-25, Phase 1, step 18 (the next action "leftover files to an unprocessed
  directory"): `finish_claim` takes an `unprocessed_dir`, and the accessions that
  failed to stage and the file-sets that were ignored, and moves a run directory with
  files left in it to `<unprocessed_dir>/<run_uid>/`, recording why each file was left
  in `unprocessed.json`, instead of keeping it in the processing area. The new
  `abandon_claim` moves the claim of a run that raised to an error directory, with the
  error in `error.json`. Tests in `api/tests/collate/test_claim.py`. Nothing calls
  them yet. CLI unchanged. PR: pending.
- 2026-11-25, Phase 1, steps 4 and 5 (the next action "a random run UID"):
  `make_run_uid` makes the UTC time, `_` and 6 random hex characters, instead of a hash
  of the input paths and the time, so two runs that list the same files in the same
  second no longer share a UID, and it no longer takes the files.
  `prepare_build_dir` takes `exclusive`, and the folder `collate()` creates its build
  directory exclusively, making another UID if one is taken. Tests in
  `api/tests/collate/test_claim.py`, `api/tests/test_staging.py` and
  `api/tests/test_collate.py::test_collate_makes_a_new_run_uid_on_a_clash`. CLI
  unchanged. PR: pending.
- 2026-11-25, Phase 1, step 0: `list_input_files` takes `metadata_table_paths` and
  leaves those files out of the listing, wherever they are listed from. A
  `--metadata-table` file kept in an input directory is then never claimed, stays in
  place for later runs, and doesn't need `--allow-unrecognised`. This reverses the
  earlier choice to claim a table with the data. Tests in
  `accessionflow/api/tests/collate/test_discover.py`. CLI unchanged. PR: pending.
- 2026-11-25, Phase 1 design, `ROADMAP.md` only: a next action for `finish_claim` to
  move any files left after staging to an unprocessed directory given as a parameter,
  and then remove the run directory. This answers the open question about the run
  directories it used to leave in the processing area. No code changes yet. PR:
  pending.
- 2026-11-25, Phase 1 design, `ROADMAP.md` only: a next action revising the collate
  flow. Each run works in `<working_dir>/<run_uid>/`, a new parameter;
  `stage_accession` comes out of the flow; an assign step labels each accession
  (`project.subject.session`) from its metadata in its place; and a new step moves each
  accession's files to the target directory as `<project>.<subject>.<session>-<run_uid>`
  for the next process. No code changes yet. PR: pending.
- 2026-11-25, Phase 1 design, `ROADMAP.md` only: a next action to make the run UID
  the UTC timestamp followed by random characters instead of a hash of the input paths,
  with the run's build directory created exclusively. Two runs that list the same files
  in the same second would otherwise get the same UID and share a claim. No code
  changes yet. PR: pending.
- 2026-11-24, Phase 1, step 17 (a fix to step 5's `remove_build_dir`): it removes
  empty subdirectories before deciding whether the run's build directory is empty.
  `Accession.save` leaves an empty `__build__` in the directory it saves into, so
  since step 5 every collate run that staged an accession kept its
  `__build__/<run_uid>/` directory and logged "Leaving build directory". Now guarded by
  `api/tests/test_collate.py::test_collate_creates_pre_label_session_dir`. CLI
  unchanged. PR: pending.
- 2026-11-24, Phase 1, step 16: `warn_if_hardlinks_unavailable` returns one file of
  each resource that can't be hard-linked, and works out the output directory it names
  from the build directory instead of assuming its layout. `claim_input_files` logs one
  warning when it has copied files into the processing area from a different file
  system. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1, step 15 (a revision of step 8): `classify_paths` returns the
  file-sets sorted by path. `fileformats` returns them in an order that can change from
  run to run (with Python's hash randomisation), which made the order of the grouped
  accessions change too. `Accession.from_paths` still has the unsorted order until it
  is removed. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1 design, `ROADMAP.md`: a new step 3, `load_metadata_tables`,
  runs with the argument checks, before the claim, because a metadata table delivered
  with the data (as the Canfield export does) is claimed with it and is no longer at
  its path when the tables are injected. Every later step moves up by one:
  `make_run_uid` is now step 4, `prepare_build_dir` 5, `claim_input_files` 6, and so
  on to `remove_build_dir`, now 19. Earlier entries in this changelog keep the numbers
  they had when they were written. PR: pending.
- 2026-11-24, Phase 1, step 10 (a revision of step 5): `claim_input_files` makes the
  run directory absolute, and `ClaimedFiles.original_of` accepts relative paths, so
  that a relative processing directory still maps the file-sets' absolute paths back to
  the original ones. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1, step 8: `Accession.from_paths` disables reading metadata with
  the public `fileset.metadata.read_disabled` setter instead of the private
  `_read_disabled`, now that `fileformats` 0.22.8, the minimum version, has it. Same
  behaviour. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1, step 7: `check_datatypes` rejects an empty `datatypes`, which
  would make classification try every installed format. The folder `collate()` calls
  it first, so it now raises before anything is created. CLI options unchanged; an
  explicitly empty `--datatype` is now an error. PR: pending.
- 2026-11-24, Phase 1, step 6 (a revision of step 5): `claim_input_files` claims the
  files into `<run_dir>/files/` (`CLAIMED_FILES_DIRNAME`, `ClaimedFiles.files_dir`)
  instead of directly into the run directory, so that an input file named
  `claimed.json` can't clash with the plan. `ClaimedFiles.original_of` now also maps a
  directory that holds claimed files, and raises `ValueError`, not `KeyError`, for a
  path outside `files_dir`. Nothing used the claim yet, so nothing needs migrating. CLI
  unchanged. PR: pending.
- 2026-11-24, Phase 1, step 5: the run UID check in `prepare_build_dir` moved to
  `accessionflow.api.staging.check_run_uid(run_uid, purpose)`, which the claim uses
  too. Same rule and message. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1 design, `ROADMAP.md`: `make_run_uid` (now step 3) runs before
  `prepare_build_dir` (now step 4), because the run UID names the run's build
  directory. New final step 18, `remove_build_dir`. PR: pending.
- 2026-11-24, Phase 1, step 4: `prepare_build_dir(output_dir, run_uid)` creates the
  run's own build directory, `<output_dir>/__build__/<run_uid>/`, so that parallel runs
  don't collide, and rejects a run UID that isn't a plain directory name. The folder
  `collate()` makes a run UID from its input paths, builds in that directory, and
  removes it afterwards, even when it raises. `warn_if_hardlinks_unavailable` still
  names the output directory in its warning. Tests revised in `test_staging.py` and
  `test_collate.py`, with a new test that the build directory is removed when collate
  raises. CLI unchanged. PR: pending.
- 2026-11-24, Phase 1, step 2: the folder source's `collate()` calls `plan_recursion`
  after `check_datatypes`, so `--recursive` with `generic/directory` or
  `generic/file-set` as a datatype fails before the build directory is created. The
  error names the datatypes by MIME-like name instead of by class. New test
  `api/tests/test_collate.py::test_collate_recursive_generic_directory_raises`. CLI
  options unchanged; the error text changes. PR: pending.
- 2026-11-24, Phase 1, step 1: the folder source's `collate()` calls
  `check_datatypes` first, so a datatype given to both `--datatype` and
  `--ignore-datatype` fails before the build directory is created. The error names
  the datatypes by MIME-like name (e.g. `['medimage/dicom-series']`) instead of by
  class. `api/tests/test_collate.py::test_collate_ignore_datatypes_contradicting_datatype_raises`
  no longer needs DICOM data, and checks that nothing is created. CLI options
  unchanged; the error text changes. PR: pending.
- 2026-11-24, Phase 1 design, `ROADMAP.md` only: the collate steps are reordered so
  that the argument checks, `check_datatypes` and `plan_recursion`, run first (steps 1
  and 2), before `prepare_build_dir` (now step 3) and the claim (now step 5). A run with
  invalid options now fails before any input file is moved. New design principle 12,
  checks before side effects. No code changes. PR: pending.
- 2026-11-24, Phase 1, `prepare_build_dir` (step 1 when done, now step 3): the folder
  source's `collate()` creates its build
  directory with `accessionflow.api.staging.prepare_build_dir`, instead of inline code
  that did the same. `api/tests/test_collate.py::test_collate_creates_build_dir` now
  also checks that collate creates an output directory that doesn't exist yet. CLI
  unchanged. PR: pending.
- 2026-11-24, Phase 1, step 0: `accessionflow.model.accession._glob_to_regex` moved to
  `accessionflow.helpers.glob2re.glob_to_regex`, unchanged, so that the model and the
  collate steps share it. Its test moved to `helpers/tests/test_glob2re.py`. CLI
  unchanged. PR: pending.

- 2026-11-24, Phase 1 design, `ROADMAP.md` only: the collate API will take the files
  to collate as `list[Path]`, and its first step will move them into a processing area
  (`<output_dir>/__processing__/<run_uid>/`), so that the rest of the collation works
  on a fixed set of files while the input directory keeps changing. `wait_period` and
  `unlink_source` are dropped from the API: completeness is checked by a later
  workflow step, and collated files are always consumed. The CLI keeps `--wait-period`
  and `--unlink-source` as deprecated options with no effect. No code changes yet.
  PR: pending.
- 2026-11-24, Phase 0: `label_api`, `deidentify_api`, `annotate_api`, `package_api`,
  the folder and Orthanc sources and `api/tests/test_collate.py` import
  `BUILD_NAME_DEFAULT` from `accessionflow.api.staging`. The folder and Orthanc
  `collate` commands import `check_loop_options` from `accessionflow.cli.runner`. CLI
  unchanged. PR: pending.

### Deprecated

- 2026-12-02, Phase 1d, S5: `accessionflow attach`. It still accepts its arguments,
  options and environment variables, but no longer attaches files: it fails (exit code
  2) with how to move them onto `collate folder` (`--secondary-input`,
  `--secondary-datatype`, `--secondary-glob`, `--secondary-id-pattern` and
  `--secondary-spaces-to-underscores`), which matches secondary files to the accessions
  it combines through its metadata store.
- 2026-11-30, Phase 1, Store-neutral labels, N3: `label folder --level`,
  `--constant-label` and `--acquisition`. They are still accepted, unchanged, with a
  warning each run and in the help: every accession is labelled with a project, subject
  and session, and `label folder` makes them from the levels (see Changed).

### Removed

- 2026-12-02, Phase 1d, S5: the `attach` export of `accessionflow.api` and its module
  `api/attach_api.py`; `Accession.attach_files`, `Accession.from_metadata_yaml` and
  `Accession.METADATA_DIR`. The `__metadata__/<name>.yaml` files are no longer read
  (see Staging layout). With no alias.
- 2026-12-01, Phase 1c, P2: the `combine_accession_runs` export of `accessionflow.api`
  and its module `api/combine_accession_api.py`, renamed (see Step API), with no alias.
- 2026-12-01, Phase 1c, P1: the `collate_accession_run` export of
  `accessionflow.sources.folder.api` and its module
  `sources/folder/api/collate_accession_run.py`, renamed (see Step API), with no alias.
- 2026-12-01, Phase 1b, A4: the `combine_accession_runs` export of
  `accessionflow.api.collate` (and `api/collate/composites.py`), moved (see Step API).
- 2026-12-01, Phase 1b, A3: the combine functions `list_accession_runs`,
  `select_quiet_groups`, `combine_accessions`, `deliver_combined` and `abandon_group`,
  replaced by `Step` classes (see Step API).
- 2026-12-01, Phase 1b, A2: the names `RunAccessionGroup`, `list_run_accessions`,
  `remove_run_accessions` and `combine_run_accessions`, renamed (see Step API), with no
  aliases.
- 2026-12-01, Phase 1b, A1: the `collate` export of `accessionflow.sources.folder.api`
  and its module `sources/folder/api/collate_api.py`, renamed (see Step API). Orthanc's
  `collate_api.py` is unchanged until Phase 3.
- 2026-11-30, Phase 1, Store-neutral labels, N5: `split_name_suffix`,
  `Accession._labels_from_dirname`, `Accession.LEGACY_LABEL_LEVELS` and
  `SessionListing.ids`: a staged name is no longer parsed into labels.
- 2026-11-30, Phase 1, Store-neutral labels, N4: `Accession.store_type`, its
  `__store_type__` metadata key (`STORE_TYPE_METADATA_KEY`) and the `store_type`
  argument of `Accession.label` and `label`; `Store.labels`, `Store.acquisition`,
  `Store.envvar_prefix` and `LabelLevel` (`model/store.py`); `make_label_command`;
  `store_label_options`, `resolve_label_options` and `StoreLabelOption`
  (`cli/label_options.py`); and the folder store's `STORE_TYPE`. `check_level_names`
  moved to `stores/folder/cli/label_cli.py`, its only user.
- 2026-11-27, Phase 1, Store-neutral labels, N1: `collate folder`'s `--store`,
  `--level`, `--constant-label` and `--folder-acquisition`, added by the CLI step and
  never released, with the per-store generation and refusal of options in
  `sources/folder/cli/collate_cli.py`.
- 2026-11-27, Phase 1, step clean-up: the step `AbandonClaim`. A failed claim is moved
  to the error directory by `ClaimInputFiles(working_dir, error_dir).clean_up(run_uid,
  error=...)`, which can't abandon with a plain message: pass an exception.
- 2026-11-26, Phase 1, removals: the old collate path, which only tests still called
  since the CLI step.
  - `Accession.from_paths` and `Accession.last_modified`. Use the collate steps in
    `accessionflow.api.collate`, or the folder `collate`.
  - The old folder `collate(input_paths, ...)`, with its `wait_period`,
    `unlink_source` and `exclude_paths` arguments and its directories and glob
    patterns as input. Use `list_input_files`, the folder `collate` and
    `combine_run_accessions`, as `collate folder` does.
  - `accessionflow/api/collate_api.py`, with `save_accessions_to_dir`, which
    `accessionflow.api` no longer exports. Use `save_to_build_dir` and
    `move_to_target`.
  - The model's private `_drop_excluded_paths` and `_recursive_collect`, which
    `discover.py` and `classify.py` had copied. `_datatype_resource_label` and
    `_DERIVED_ID` moved to `accessionflow/api/collate/group.py`.
  - `from_paths`' run-UID form, `<6 hex>YYYYMMDDHHMMSS`, from
    `accessionflow.helpers.run_uid` (`RUN_UID_RE`, `split_run_uid` and
    `run_uid_time`).

  CLI unchanged. PR: pending.
- 2026-11-25, Phase 1: `accessionflow.api.collate.stage_accession`. Use
  `assign_labels` and then `move_to_target`. PR: pending.
- 2026-11-24, Phase 1, step 16:
  `accessionflow.api.collate_api.warn_if_hardlinks_unavailable`. Use
  `accessionflow.api.collate.warn_if_hardlinks_unavailable`. PR: pending.
- 2026-11-24, Phase 0: `accessionflow.api.collate_api.BUILD_NAME_DEFAULT`. Use
  `accessionflow.api.staging.BUILD_NAME_DEFAULT`, or `accessionflow.api.BUILD_NAME_DEFAULT`,
  which is still exported. PR: pending.
- 2026-11-24, Phase 0: `accessionflow.cli.collate_cli.check_loop_options`. Use
  `accessionflow.cli.runner.check_loop_options`. PR: pending.

### Step API

#### Phase 1 collate steps

A reference for the collate step functions, moved from `ROADMAP.md` when they were
done (2026-11-24). The dated entries below record how each was added and changed. The
"From" column gives the code each step was taken from, as of commit `670a0e4` on `main`:
line numbers are in `accessionflow/model/accession.py` unless another file is named.

The run order, moved from `ROADMAP.md` (2026-11-26), with the kind of each step:

| # | Step | Module | Kind |
| --- | --- | --- | --- |
| 0 | `list_input_files` | `discover.py` | before collate, used by the CLI |
| 1 | `check_datatypes` | `classify.py` | checks the arguments, the first step of the API |
| 2 | `plan_recursion` | `classify.py` | checks the arguments |
| 3 | `load_metadata_tables` | `metadata.py` | reads and checks the metadata tables |
| – | `merge_path_metadata` | `metadata.py` | checks and translates the path-metadata patterns, for step 11 |
| 4 | `make_run_uid` | `claim.py` | batch |
| 5 | `prepare_build_dir` | `api/staging.py` | batch |
| 6 | `claim_input_files` | `claim.py` | batch, the first step that changes the input |
| 7 | `expand_claimed_paths` | `classify.py` | batch |
| 8 | `classify_paths` | `classify.py` | batch |
| 9 | `drop_ignored_filesets` | `classify.py` | batch |
| 10 | `disable_metadata_reading` | `classify.py` | batch |
| 11 | `apply_path_metadata` | `metadata.py` | batch |
| 12 | `tag_fileset_types` | `metadata.py` | batch |
| 13 | `inject_fileset_tables` | `metadata.py` | batch |
| 14 | `group_into_accessions` | `group.py` | batch |
| 15 | `inject_accession_tables` | `metadata.py` | batch |
| 16 | `warn_if_hardlinks_unavailable` | `save.py` | batch |
| 17 | `assign_labels` | `assign.py` | **per accession** |
| 18 | `move_to_target` | `save.py` | **per accession** |
| 19 | `finish_claim` | `claim.py` | batch |
| 20 | `remove_build_dir` | `api/staging.py` | batch |

Modules are in `accessionflow/api/collate/` unless shown otherwise. Steps 1–16, 19 and 20
run once per collation. Steps 17 and 18 run once per accession, and are the unit that a
flow maps over. Steps 1–3 and `merge_path_metadata` only read and check the arguments, so
they run before any step that changes the file system (principle 12).

The steps fall into eight groups. In the table, `#` is the step's number in the run
order; the steps in a group marked `–` are helpers that the numbered step uses,
or the record a step returns. Each group's table gives each step's signature, its
module in `accessionflow/api/collate/` (unless another path is shown), where it was
taken from, and what it does. Steps 9 and 10 were swapped on 2026-11-26, when the
composites were restructured to follow these groups (see the dated entries).

| Group | Steps |
| --- | --- |
| List input files | 0 `list_input_files` |
| Check parameters | 1 `check_datatypes`, 2 `plan_recursion`, 3 `load_metadata_tables` |
| Set up the run directory | 4 `make_run_uid`, 5 `prepare_build_dir`, 6 `claim_input_files` |
| Determine the file-sets | 7 `expand_claimed_paths`, 8 `classify_paths`, 9 `drop_ignored_filesets` |
| Apply metadata | 10 `disable_metadata_reading`, 11 `apply_path_metadata`, 12 `tag_fileset_types`, 13 `inject_fileset_tables` |
| Form accessions | 14 `group_into_accessions`, 15 `inject_accession_tables` |
| Assign and deliver | 16 `warn_if_hardlinks_unavailable`, 17 `assign_labels`, 18 `move_to_target` |
| Clean up | 19 `finish_claim`, 20 `remove_build_dir` |

Steps 1–16, 19 and 20 run once per collation; steps 17 and 18 run once per accession. Within
the groups, `drop_ignored_filesets` (10) is listed with the file-set steps and
`disable_metadata_reading` (9) with the metadata steps; the two are independent (neither
reads metadata), so either order gives the same result. The existence check in
`from_paths` (L973-978) isn't needed, because the claim handles missing files.

##### List input files

Choosing the files, before collation starts. Not part of the collate API itself.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 0 | `list_input_files(input_paths, exclude_paths=(), metadata_table_paths=()) -> list[Path]` | `discover.py` | L920-971, `_drop_excluded_paths` L231 | Expands directories and glob patterns into a sorted list of files without duplicates, as the CLI's `INPUT_PATHS` and `--exclude-path` do today, and applies `fix_long_path`. Every directory is listed in full, so a directory datatype in it (e.g. a DICOM directory) is kept whole. The listing is the same with or without `--recursive`, which only changes classification (step 7), so the function has no `recursive` argument. Hidden files and directories are skipped at every depth, since they are often uploads in progress; a hidden file named as an input path is still listed. Symlinked directories aren't followed. An exclude pattern that matches a directory excludes everything in it. Excluded files are never listed, so they are never moved The files of the metadata tables (`metadata_table_paths`) are left out wherever they are listed from, compared as files (`os.path.samefile`, for files with a table's base name), so a table kept in an input directory stays in place. |

##### Check parameters

Only read and check, so a bad configuration fails before anything is created or moved (principle 12).

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 1 | `check_datatypes(datatypes, ignore_datatypes=()) -> None` | `classify.py` | L888-897 | Raises if no datatype is given (`fileformats.core.from_paths` with no candidates tries every installed format), or if a datatype is both wanted and ignored, naming the datatypes by MIME-like name. Called first by the folder `collate()`. `from_paths` keeps its own copy of the check until it is removed, since the model can't import from the API |
| 2 | `plan_recursion(datatypes, ignore_datatypes=(), recursive=False) -> RecursionPlan` | `classify.py` | L899-918 | Pure: returns a new `ignore_datatypes` list and doesn't change its input. `RecursionPlan` is a `NamedTuple` of `(recurse_into_dirs, ignore_datatypes)`. Rejects the generic directory and file-set types with `recursive`, naming the datatypes by MIME-like name. For recursion over files only, adds `Directory` to the ignored datatypes. The folder `collate()` calls it before `prepare_build_dir`, discarding the result until step 7 uses it; `from_paths` keeps its own copy until it is removed |
| 3 | `load_metadata_tables(metadata_tables=None) -> list[MetadataTable]` | `metadata.py` | `MetadataTable.table` (lazy today) | Reads every `--metadata-table` into memory and checks that its join columns are in it, before the claim. A table is often delivered with the data (the Canfield export writes its CSV into the input directory), so it is claimed with the files around it and is no longer at its path when the tables are injected; the loaded rows are kept in the `MetadataTable`, which pickles with them. A missing, unreadable or mismatched table fails before anything is created or moved Since `list_input_files` leaves the tables out, a table in an input directory is no longer claimed; loading early still fails a bad table before the claim, and lets the tables be passed between tasks. |
| – | `merge_path_metadata(path_metadata=(), path_metadata_regex=()) -> list[PathMetadataRegex]` | `metadata.py` | `sources/folder/api/collate_api.py` | Translates the glob-like `--path-metadata` patterns (`accessionflow.helpers.path_pattern.path_metadata_pattern_to_regex`) and merges them with `--path-metadata-regex`, patterns first. Raises `ValueError` on a bad pattern, so it runs with the checks. Its result is given to `apply_path_metadata` (step 11). Moved from the folder source on 2026-11-26 |

##### Set up the run directory

Make the run's UID and build directory, and take ownership of the input files.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 4 | `make_run_uid(now=None, rng=None) -> str` | `claim.py` | L980-988 | The UTC time as `YYYYMMDDHHMMSS`, an underscore, and 6 random hex characters (`secrets.token_hex(3)`), e.g. `20261125073856_a3f09c`; the clock and the random source can be injected (principle 5). UIDs sort by time, and two runs in the same second get different ones. No `.` or `-`, so it still follows the labels in a staged directory's name. It names the run's build directory, its claim directory and its accessions. Made once per run; a new run creates its build directory exclusively and makes another UID if it is taken, and a retry passes the same UID on. Until 2026-11-25 it was the first 6 hex characters of a SHA-256 over the files' sorted absolute paths, then the time, which gave two runs listing the same files in the same second the same UID. |
| 5 | `prepare_build_dir(output_dir, run_uid, exclusive=False) -> Path` | `api/staging.py` | `sources/folder/api/collate_api.py:293-297` | Creates and returns the run's own build directory, `<output_dir>/__build__/<run_uid>/`, so that runs writing to the same output directory at the same time don't collide. With `exclusive=True`, for a new run, raises `FileExistsError` if it already exists, so a UID another run has taken is caught; by default it reuses it, for a retry. Checks the run UID first (`check_run_uid`): a single path component, not hidden, not starting with `__`. Added in Phase 0; given the run UID and `exclusive` in Phase 1. |
| 6 | `claim_input_files(input_files, processing_dir, run_uid, source_roots=None) -> ClaimedFiles` | `claim.py` | new | Moves each file into `processing_dir / run_uid`, keeping its path relative to the common directory of the source roots, so that directory datatypes and file names that repeat across directories survive. The roots default to each file's directory; the CLI will pass its input directories. On the same file system a claim is an atomic `os.rename`. Across file systems (`EXDEV`) the file is copied to a hidden temporary name, the source is checked to be unchanged (size and modification time), the copy is renamed into place and the source is deleted. A changed source is left for the next run. A file that has disappeared since it was listed is logged and skipped. Checks the run UID and the roots before anything is moved (principle 12). With no files, nothing is created. Known limits: on one file system, a file still being written is moved and goes on growing in the processing area (completeness is checked by a later step); across file systems, two runs claiming the same file at once can both copy it |
| – | `ClaimedFiles` | `claim.py` | new | A frozen attrs record that pickles: the run directory, the base the layout is relative to, the source roots, and each claimed file's original path. The files are claimed into `files_dir`, the run directory's `files/` subdirectory (`CLAIMED_FILES_DIRNAME`), apart from the plan, so that no input file can clash with `claimed.json`. `claimed_roots` gives the roots' equivalents in `files_dir`, for step 7, and `original_of` the original path of a claimed file or of a directory that holds claimed files (e.g. a directory datatype), for step 11. `ClaimedFiles.load(run_dir)` rebuilds it from `claimed.json`. `run_dir` is always absolute, as file-sets' paths are, and `original_of` accepts relative paths too. The plan is written atomically once, before any file moves; it isn't rewritten after each move, which would be quadratic for large runs. A retry with the same `run_uid` uses the saved plan and reads each file's state from the file system: a file already claimed is skipped, and a source left behind by a crash after a copy across file systems is deleted if it is unchanged (principle 9) |

`PROCESSING_NAME_DEFAULT = "__processing__"` and `CLAIMED_MANIFEST = "claimed.json"` are
exported with the steps. The processing area defaults to `<output_dir>/__processing__`, on the same file system
as the staging directory, so that saving into the build directory can still hard-link.
The claim is only atomic when the source is on that file system too.
`claim_input_files` logs one warning when it has copied files across file systems,
the claim's counterpart to `warn_if_hardlinks_unavailable`; only the claim
knows whether it renamed or copied, so there is no separate step.

##### Determine the file-sets

Turn the claimed files into file-sets of the wanted datatypes.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 7 | `expand_claimed_paths(claimed, datatypes, recursion, recursive=False) -> list[Path]` | `classify.py` | L920-968 | Takes the `RecursionPlan` from step 2. Applies today's expansion rules to the outermost claimed roots: without `recursive`, each root's top-level entries (so a subdirectory such as a DICOM directory is classified whole); with `recursive` and only file datatypes, every claimed file (the directories that today's glob also lists, only for `Directory` to drop them, are left out); with `recursive` and a directory format among the wanted or ignored datatypes, the prune-on-match walk, copied from `_recursive_collect` (L265) as `_walk_pruning`, so `--recursive` and directory datatypes behave as they do now. Only claimed files and the directories that hold them are returned, so a leftover temporary file or anything else in the run directory is never classified. A root inside another root is dropped, so nothing is listed twice; the caller claims with its input directories as the source roots to get today's top-level entries. `from_paths` keeps `_recursive_collect` until it is removed |
| 8 | `classify_paths(fspaths, datatypes, ignore_datatypes=(), allow_unrecognised=()) -> list[FileSet]` | `classify.py` | L990-999 | `fileformats.core.from_paths` with the wanted datatypes before the ignored ones, so the first match wins and a wanted datatype beats an ignored one. The file-sets are returned sorted by path, because `fileformats` returns them in an order that changes from run to run, and with it the order of the accessions. `ignore_datatypes` is `RecursionPlan.ignore_datatypes` from step 2. File-sets of ignored datatypes are returned; step 10 drops them. The `allow_unrecognised` regular expressions are matched from the start of each path's base name, and any other unrecognised path raises `FormatMismatchError` |
| 9 | `drop_ignored_filesets(filesets, datatypes, ignore_datatypes=()) -> list[FileSet]` | `classify.py` | L1009-1019 | Returns a new list without the file-sets of the ignored datatypes (`RecursionPlan.ignore_datatypes`), matched with `isinstance`. A wanted datatype wins, so a wanted `DirectoryOf[Json]` isn't dropped because `Directory` is ignored. The dropped file-sets' files stay in the processing area, for `finish_claim` to report |

##### Apply metadata

Add metadata to the file-sets from their paths, their types and the metadata tables.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 10 | `disable_metadata_reading(filesets, dont_read_metadata=()) -> list[FileSet]` | `classify.py` | L1000-1007 | Sets the public `fileset.metadata.read_disabled` (in `fileformats` 0.22.8, the minimum version) on each file-set that is an instance of one of the datatypes, so a subclass matches too. Changes the file-sets in place and returns the same ones. `from_paths` now uses the public setter too, which resolves its TODO |
| 11 | `apply_path_metadata(filesets, path_metadata_regex=(), claimed=None) -> list[FileSet]` | `metadata.py` | L1021-1035 | Matches each regular expression, in order, against the path of each file-set of its datatype (`fspath`, or `parent` for a file-set of several files such as a DICOM series), mapped back to its **original** path with `claimed.original_of`, so `--path-metadata` and `--path-metadata-regex` patterns, including ones anchored with `/`, match the same paths as today. A later pattern wins for the same field. A pattern that doesn't match raises `ValueError` naming the original path. Changes the file-sets' metadata in place and returns them. No progress bar. Without `claimed`, the file-sets' own paths are matched |
| 12 | `tag_fileset_types(filesets) -> list[FileSet]` | `metadata.py` | L1037-1041 | Sets each file-set's `__datatype__` field (`Accession.TYPE_METADATA_KEY`) to its `type_name`, e.g. `DicomSeries`, for use in `--accession`, `--acquisition` and `--resource` specs. Uses `setdefault`, so a value already set is kept: a path-metadata group of the same name (step 11 runs first) or a header field. The metadata tables (step 13) come after it and can override it. Changes the file-sets in place and returns them |
| 13 | `inject_fileset_tables(filesets, metadata_tables=None) -> list[FileSet]` | `metadata.py` | L1043 | `MetadataTable.inject_list` on the file-sets: only `fileset` tables apply, joined on the file-sets' metadata (e.g. a path-metadata field), and every column of the one matching row is merged; several matching rows raise `ValueError`. Changes the file-sets in place and returns them |

##### Form accessions

Group the file-sets into accessions, acquisitions and resources, and add the accession-level tables.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 14 | `group_into_accessions(filesets, accession_uid_field, acquisition_id_field=(), resource_field=(), on_resource_clash="error", run_uid=None) -> list[Accession]` | `group.py` | L1045-1118 | Uses the three steps above and `Accession.add_resource`, which applies the clash policy. Returns the accessions in the order their first file-sets came in, each with the run UID. Keeps its progress bar: this is where the file-sets' headers are first read for their ID fields, which can take minutes for a large DICOM delivery |
| – | `resource_label_for(fileset, resource_field=()) -> (label, derived)` | `group.py` | L1054-1072 | A DICOM collection from the `ImageType` of its first file (`dicom_image_type_to_resource_label`), or 'DICOM'; with no `--resource` spec, from the file-set's type (`_datatype_resource_label`, L169), marked derived; otherwise from the matching `--resource` spec |
| – | `acquisition_id_for(fileset, acquisition_id_field, resource_label) -> (acquisition_id, derived)` | `group.py` | L1073-1081 | From the `--acquisition` spec that matches the file-set's datatype, or, if none does, the resource's label, marked derived. The `_DERIVED_ID` sentinel (L66) stays inside |
| – | `clash_hint_for(acquisition_derived, resource_derived) -> str \| None` | `group.py` | L1082-1096 | The hint added to a resource-name clash when the IDs were derived, naming the specs to give |
| 15 | `inject_accession_tables(accessions, metadata_tables=None) -> list[Accession]` | `metadata.py` | L1119-1128 | `MetadataTable.inject_list` on the accessions, then their acquisitions, then their resources, as today; only tables of the matching row frequency apply. An accession's or acquisition's metadata includes the fields its file-sets agree on, so it can join on e.g. `PatientID`. Changes the metadata in place and returns the same accessions |

`dicom_image_type_to_resource_label` stays in `model/accession.py`, because the Orthanc
source uses it too. Until `from_paths` is removed, `group.py` imports
`_datatype_resource_label` and `_DERIVED_ID` from the model, which still uses them; they
move into `group.py` with the removal.

##### Assign and deliver

Label each accession and deliver it to the target directory as `<labels>_<run_uid>`. `assign_labels` and `move_to_target` are the per-accession unit. Until 2026-11-25 step 17 was `stage_accession`, which delivered unlabelled accessions as `_.<uid>` for the `label` stage.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 16 | `warn_if_hardlinks_unavailable(accessions, build_dir, copy_mode, conversion_map=None) -> list[Path]` | `save.py` | L118-169 | Moved here from `api/collate_api.py`, which imports it. Same checks and warning, now also returning one file of each resource that can't be hard-linked. The output directory it names is worked out from the build directory (`<output_dir>/__build__/<run_uid>`), or is the build directory itself if it isn't in a `__build__` directory. Once collate claims its input, it compares the processing area, not the source, with the build directory, so it only warns if the processing area is put elsewhere |
| 17 | `assign_labels(accession, label_fields, acquisition_field=None, constant_labels=None, store_type=None) -> Accession` | `assign.py` | `api/label_api.py`, `Accession.label` | Labels the accession from its metadata, e.g. XNAT's project, subject and session, with constant labels, an acquisition description and the store type. Raises `LabelsNotAssignedError` (an `AccessionParseError`) naming the missing fields, instead of using placeholder labels, so the accession is passed to `finish_claim` as failed. Changes the accession in place and returns it. |
| 18 | `move_to_target(accession, build_dir, output_dir, claimed, copy_mode=hardlink_or_copy, collation_map=None, conversion_map=None) -> Path` | `save.py` | `api/collate_api.py:83-106` | Delivers a labelled accession to `<output_dir>/<labels>_<run_uid>/` (`Accession.staging_dirname`): `save_to_build_dir`, then `move_into_place`, then `remove_claimed_files`. Raises `ValueError` if the accession isn't labelled. Raises on failure; a failure before the move leaves the target untouched and the files in the processing area. Once the move succeeds it writes a marker, `build_dir/<dirname>.staged` (`STAGED_MARKER_SUFFIX`), so a retry after a failed delete skips the save and the move and only deletes; a crash in the instant between the move and the marker still makes the retry fail on the move, without losing data. Replaces `stage_accession`. |
| – | `save_to_build_dir(accession, build_dir, copy_mode=hardlink_or_copy, collation_map=None, conversion_map=None) -> Path` | `save.py` | L87-97 | Removes the accession's scratch directory (`build_dir/<staging_dirname>`) left by an earlier attempt, then `Accession.save`s it there (principle 9). Doesn't touch the run's shared `build_dir/__build__` |
| – | `remove_claimed_files(accession, claimed) -> list[Path]` | `save.py` | L100-106 | Deletes the accession's files from the processing area (a directory datatype's directory with `rmtree`), skipping any already gone, so it can be retried. Refuses, before deleting anything, if any file isn't in `claimed.files_dir`, so it never deletes from a live input. Always run, replacing the optional `unlink_source`. Empty directories are left for `finish_claim` |

The wait-period check (L71-81) is removed, with `Accession.last_modified`
(`model/accession.py:2026`), which nothing else uses.

##### Clean up

Remove what the run leaves in the processing area and the build directory.

| # | Step | Module | From | Notes |
| --- | --- | --- | --- | --- |
| 19 | `finish_claim(claimed, unprocessed_dir, failed=(), ignored=()) -> list[Path]` | `claim.py` | new | After staging: deletes any hidden `.<name>.claiming` file left by a copy across file systems that was stopped part way (its source is still in the input), and prunes the empty directories (`prune_empty_dirs`). If no files are left, removes the run directory. Otherwise writes `unprocessed.json` (`UNPROCESSED_MANIFEST`) into it, giving for each file left its path, its original path and why it was left (`failed`, with the accession and its error, for the files of the `failed` accessions; `ignored`, with its datatype, for the `ignored` file-sets; otherwise `unrecognised`), and moves the whole run directory, plan included, to `<unprocessed_dir>/<run_uid>/`. Returns the files' new paths. Safe to retry. |
| 20 | `remove_build_dir(build_dir) -> list[Path]` | `api/staging.py` | new | Removes empty subdirectories first (`prune_empty_dirs`), including the empty `__build__` that `Accession.save` leaves, then the run's build directory if no files are left. Otherwise keeps it, logs a warning and returns what is left. `__build__` itself stays, as other runs share it. |
| – | `abandon_claim(claimed, error_dir, error) -> Path` | `claim.py` | new | For a run that raises after the claim: tidies the run directory as `finish_claim` does, writes the error (type, message and traceback) to `error.json` (`ERROR_MANIFEST`) in it, and moves it to `<error_dir>/<run_uid>/`. The composite calls it in an `except` and re-raises. |

#### Phase 1 design records

The design changes made to Phase 1 after its steps were first planned, moved from
`ROADMAP.md` when they were done (2026-11-25). Each gives the decisions taken, then the
plan as it was written. They also settled the roadmap's open question about the run
directories `finish_claim` used to leave in `__processing__`: their files go to an
unprocessed directory, and a run that raises after the claim goes to an error
directory.

##### a random run UID

Status: **Done** (2026-11-25). The UID is `YYYYMMDDHHMMSS_<6 random hex characters>`,
e.g. `20261125073856_a3f09c`; the underscore makes it easier to read and is safe
everywhere the UID goes. `prepare_build_dir(output_dir, run_uid, exclusive=False)`
creates a new run's directory exclusively with `exclusive=True`, and the folder
`collate()` makes up to five UIDs until one is free. See `CHANGELOG.md`.

**Keep the timestamp and replace the path hash with random characters.** Today
`make_run_uid` (step 4) is the first 6 hex characters of a SHA-256 over the files' paths,
then the UTC time to the second. The timestamp is worth keeping: run directories sort
by time, and a staged accession's name (`<labels>.<run_uid>`) shows when it was
collated. The hash adds little:

- It's too short to identify or check the file list, and the timestamp already makes
  every run's UID different, so it doesn't make the UID reproducible either. A retry
  has to be passed the original UID whichever way it is made.
- **Two runs that list the same files in the same second get the same UID.** This is
  the race the claim exists for, e.g. two workers polling one input directory. The
  second run would find the first's `claimed.json`, take itself for a retry, use the
  first's plan, count the files the first moved as already claimed, and both would
  process the same files in the same run and build directories. With a random part,
  they get separate run directories, and each file's atomic rename goes to exactly one
  of them.
- It costs about 3 µs a file (3 s for a million files), only to build and sort the
  path strings.

A random name checked for existence before it is created would still race: two runs
can both see it free. The directory is instead created exclusively, so a clash is
caught rather than only unlikely.

Changes:

- **`make_run_uid(now=None, rng=None) -> str`** returns the UTC time as
  `YYYYMMDDHHMMSS` followed by random hex characters (e.g. `secrets.token_hex(3)`, 6
  characters, or more). It no longer takes the input files. The random source can be
  injected for tests, as the clock can (principle 5). The UID still holds no `.`, so it
  still parses back from staged directory names (`_labels_from_dirname`).
- **The run's directories are created exclusively.** The first directory a run
  creates, its build directory (`prepare_build_dir`, step 5), uses `mkdir` without
  `exist_ok`, and the run makes a new UID if that raises `FileExistsError`. A retry
  passes its UID on and skips the creation (e.g. an `exist_ok`/`retry` argument), and
  the claim keeps reading an existing `claimed.json` as a retry, which a real retry
  relies on.
- **The interim call in the folder `collate()`** (`make_run_uid` on its input paths)
  becomes `make_run_uid()`.
- **Tests:**
  - the format: time first, then the random part, with no `.`
  - an injected clock and random source give a fixed UID
  - two calls in the same second differ
  - an exclusive-create clash gives a fresh UID
  - the round trip through `_labels_from_dirname`
  - the pinned-hash, file-order and relative-path tests in
    `api/tests/collate/test_claim.py` go
- **Records:** the step 4 rows of the CHANGELOG reference, a Step API entry for the
  changed signature, and a Staging layout entry for the new run-directory names (data
  already staged doesn't need draining: old and new UIDs both parse).

##### the revised flow

Status: **Done** (2026-11-25), with these decisions:

- The run directory, `<working_dir>/<run_uid>/`, holds only the claimed input
  (`claimed.json` and `files/`); `claim_input_files` takes `working_dir` (renamed from
  `processing_dir`). Accessions are built in `<output_dir>/__build__/<run_uid>/`, on
  the target's file system, so the final rename is atomic.
- `output_dir` is the target directory.
- Step 17, `assign_labels`, labels each accession from its metadata (`Accession.label`)
  and raises `LabelsNotAssignedError` instead of using placeholder labels, so an
  accession that can't be labelled is passed to `finish_claim` as failed and its files
  go to the unprocessed directory.
- Step 18, `move_to_target`, replaces `stage_accession`: it saves the labelled
  accession, moves it to `<output_dir>/<labels>_<run_uid>/` and deletes its claimed
  files, with the same retry marker.
- Labelled directories are named `<labels>_<run_uid>` by every stage
  (`Accession.staging_dirname`). The run UID contains `_` itself, so it is recognised by
  its whole pattern at the end of the name (`helpers/run_uid.py`, `split_run_uid`);
  `_` also avoids the legacy `-` delimiter. A run UID that isn't recognisable keeps
  `.`. Old `<labels>.<run_uid>` names still load.
- The `label` command is retired once every source labels in collate (see the CLI
  section and Phase 5).

The plan as it was written:

The collate flow changes in four ways:

1. **Each run works in `<working_dir>/<run_uid>/`.** `working_dir` is a new parameter
   of the collate API. It replaces the run's two areas under the output directory,
   `__processing__/<run_uid>/` (the claimed input) and `__build__/<run_uid>/` (the
   scratch for saving), with one directory per run.
2. **`stage_accession` (step 17) comes out of the flow.** Accessions are no longer
   saved to the output directory under a pre-label name (`_.<uid>`) for a separate
   `label` stage to pick up.
3. **An assign step takes its place.** It assigns each accession its labels,
   `project.subject.session`, from its metadata. This is the job the `label` stage
   does today (`api/label_api.py::label`, `Accession.label` at
   `model/accession.py:1088`), brought into collate.
4. **A new step after the assign step moves each accession's files to the target
   directory** for the next process, in a directory named
   `<project>.<subject>.<session>-<run_uid>`.

The order after grouping (step 14) becomes:

| Step | Replaces | Kind |
| --- | --- | --- |
| `inject_accession_tables` | step 15, unchanged | batch |
| `warn_if_hardlinks_unavailable` | step 16, now comparing `working_dir` with the target directory | batch |
| assign: label each accession from its metadata | step 17, `stage_accession` | per accession |
| move to the target directory, `<project>.<subject>.<session>-<run_uid>/` | new | per accession |
| finish the run: move what is left to the unprocessed directory (`finish_claim`), or to the error directory if the run raised (`abandon_claim`), and remove the run directory | steps 18 and 19, `finish_claim` and `remove_build_dir` | batch |

Steps 0–14 are unchanged, except that `prepare_build_dir` (step 5) and
`claim_input_files` (step 6) use `<working_dir>/<run_uid>/` instead of the two areas
under the output directory.

To confirm before the design is detailed:

- **The layout inside `<working_dir>/<run_uid>/`:** e.g. `claimed.json`, `claimed/`
  for the claimed input and `build/` for saving, so that the input, which is the only
  copy until it has been moved on, stays apart from disposable scratch.
- **Labelling options:** which options supply the label fields, the constant labels
  and the acquisition description. Today they belong to each store's `label` command
  (`--label`, store type), and would be new options on `collate folder`. Adding options
  keeps the CLI backwards compatible (principle 11).
- **Accessions whose labels can't be assigned** (a field missing from the metadata):
  today the `label` stage saves them to `__invalid__`. Are they left in the run
  directory for `finish`, or moved to an invalid area of the target directory?
- **What the move step moves:** the claimed files themselves, renamed into the target
  layout (one rename per file, no copy), or the accession saved into `build/` and then
  renamed into place, as `stage_accession` does, with its manifests and metadata files.
  Retrying the move needs the same care as `stage_accession`'s marker.
- **The directory name:** `<project>.<subject>.<session>-<run_uid>` separates the run
  UID with `-`, where today's staged names use `.` (`staging_dirname`,
  `_labels_from_dirname`). Labels can contain `-`, so the name has to be split at the
  last `-`, and the run UID must never contain one; the parser and `staging_dirname`
  change to match.
- **The `label` stage and Phase 5:** with labelling in collate, does the `label` command
  stay for other sources (e.g. Orthanc), or is it retired? Phase 5 is replanned
  accordingly, and the store commands that read the staged directories (`store xnat`,
  `store folder`) must accept the new names.
- **The output directory parameter:** whether `output_dir` becomes the target
  directory, or a separate target parameter is added.

##### leftover files to an unprocessed directory

Status: **Done** (2026-11-25), with these decisions:

- `finish_claim(claimed, unprocessed_dir, failed=(), ignored=())` moves the whole run
  directory, with its plan, to `<unprocessed_dir>/<run_uid>/`, after writing
  `unprocessed.json` into it: for each leftover file, its path, its original path, and
  why it was left (`failed` with the accession and its error, `ignored` with its
  datatype, or `unrecognised`). With nothing left, the run directory is removed.
- A run that raises after the claim moves its claim to an **error directory** instead:
  the new `abandon_claim(claimed, error_dir, error)` moves the run directory to
  `<error_dir>/<run_uid>/`, with the error in `error.json`. The composite calls it in
  an `except` and re-raises.
- Both move with a rename on one file system, and across file systems with a copy to a
  hidden name, a rename into place and a delete, safe to retry.

The plan as it was written:

**Part of `finish_claim` (step 18) is to move any files that are left to an unprocessed
directory, which is given as a parameter.** Today it keeps the run directory, with its
plan, and reports the files left in it. They are files that no datatype recognised but
`--allow-unrecognised` let through, file-sets of an `--ignore-datatype`, and the files of
accessions that failed to stage, and they are the only copies, since the claim moved
them out of the input. Moving them to one known place, outside the processing area,
makes them easy to find and deal with, and lets the run directory always be removed.
This answers the open question about what happens to the run directories that
`finish_claim` leaves.

Changes:

- **A new `unprocessed_dir` parameter** for `finish_claim`, and for the collate API and
  the composites that call it. It becomes the "finish the run" step of
  the revised flow.
- **`finish_claim` moves each leftover file** into `unprocessed_dir` after deleting any
  `.claiming` temporary files and pruning the empty directories, then removes the run
  directory. It returns the files' new paths and logs one warning, giving their count
  and where they went.
- **The move is safe to retry** (principle 9): a file already moved is skipped, and the
  run directory is only removed once every leftover has been moved. Across file systems
  the move is a copy, a check and a delete, as in the claim.

To confirm:

- **The layout in `unprocessed_dir`:** e.g. `<unprocessed_dir>/<run_uid>/`, keeping each
  file's path relative to the source roots, so that files from different runs, and
  repeated names, don't collide and can be traced back.
- **Whether the plan (`claimed.json`) goes with them**, so that each file's original
  path is kept.
- **Whether the reason a file was left is recorded** (unrecognised, ignored, or failed
  to stage, with the error), e.g. in a manifest next to the files. `finish_claim` can
  only tell the first two apart from the third if the composite passes it the errors
  from staging.
- **A run that raises after the claim** (e.g. a `FormatMismatchError` for an
  unrecognised file) never reaches `finish_claim`. Should the composite call it in a
  `finally`, as it does `remove_build_dir`, so that its files are moved to
  `unprocessed_dir` too?
- **The CLI option** that supplies it (e.g. `--unprocessed-dir`), its default, and how it
  fits with `working_dir` in the revised flow.

#### Phase 1 composites

The composites of the collate steps, moved from `ROADMAP.md` when they were done
(2026-11-26), with the two Phase 1 test items they completed. The dated entries record
each step's changes.

Later the same day, C2's `collect_accessions` and C3's `deliver_accessions` were
restructured into four composites, one per stage of a run: `build_filesets`,
`apply_fileset_metadata`, `build_accessions` and `move_accessions` (see the dated
entries). The record below is as C1–C5 were built. As planned:

> Plain-Python sequences of the steps, which the CLI runs; the flows
> repository wraps the same steps in the same order (principle 10). Their signatures can
> change. They are built in five steps, each one PR that keeps the suite green and adds
> its own `CHANGELOG.md` entry. The folder `collate()` keeps its many callers (the CLI and
> about 20 tests, all with `input_paths=...`) until the CLI step, so the new composite is
> built alongside it, and the name `save_accessions_to_dir` stays with the old function in
> `api/collate_api.py` until the removals step.

##### C1. Collect the failures, not only their messages

Status: **Done** (2026-11-25).

- `for_each_accession(accessions, step, desc, raise_errors=False, name_of=...)`
  (`api/staging.py`) returns `list[tuple[T, str]]`, each failed item with its error
  message, instead of `list[str]`, because `finish_claim` needs the failed accessions.
  `log_stage_summary` is given the messages. Nothing but its tests calls it yet; they
  are updated in `api/tests/test_staging.py`.

##### C2. `collect_accessions`, steps 7–15

Status: **Done** (2026-11-26). In a new `accessionflow/api/collate/composites.py`.

```python
collect_accessions(
    claimed, datatypes, recursion, *, accession_uid_field, recursive=False,
    allow_unrecognised=(), dont_read_metadata=(), path_metadata_regex=(),
    metadata_tables=(), acquisition_id_field=(), resource_field=(),
    on_resource_clash="error", run_uid=None,
) -> CollectedAccessions
```

- Runs `expand_claimed_paths`, `classify_paths`, `disable_metadata_reading`,
  `drop_ignored_filesets`, `apply_path_metadata` (with `claimed`),
  `tag_fileset_types`, `inject_fileset_tables`, `group_into_accessions` and
  `inject_accession_tables`, in the order of the steps table.
- `CollectedAccessions` is a frozen attrs record that pickles: the `accessions`, and the
  `ignored` file-sets (the classified file-sets `drop_ignored_filesets` dropped), which
  `finish_claim` needs.
- A `FormatMismatchError` from classification names the claimed paths, so a note
  (`add_note`) lists the unrecognised files' original paths (`claimed.original_of`)
  and the run directory.
- Tests: `api/tests/collate/test_composites.py`, which took over the tests that
  chained steps 7–14 by hand from `test_group.py` and `test_metadata.py`.
- **Found:** with `--recursive`, a directory that matches an ignored directory format
  (e.g. `DirectoryOf[Csv]`) was skipped whole by `expand_claimed_paths`, so
  `finish_claim` recorded its files as `unrecognised` instead of `ignored`. Fixed in
  C4.

##### C3. `deliver_accessions`, steps 16–18

Status: **Done** (2026-11-26). In `composites.py`.

```python
deliver_accessions(
    accessions, build_dir, output_dir, claimed, label_fields, *,
    acquisition_field=None, constant_labels=None, store_type=None,
    copy_mode=hardlink_or_copy, collation_map=None, conversion_map=None,
    raise_errors=False,
) -> list[tuple[Accession, str]]
```

- `warn_if_hardlinks_unavailable`, then `for_each_accession` over `assign_labels`
  followed by `move_to_target`.
- Returns the accessions that failed, with their errors, including
  `LabelsNotAssignedError`, ready for `finish_claim`.
- Tests, in `api/tests/collate/test_composites.py`:
  - one accession delivered, one that can't be labelled and one whose save fails. This
    is `test_claim.py`'s end-to-end test, moved and run on `collect_accessions` and
    `deliver_accessions`.
  - all delivered
  - `raise_errors=True` raising the first failure
  - the hard-link warning given once, before anything is delivered

##### C4. The new folder composite, `collate_files`

Status: **Done** (2026-11-26). In `sources/folder/api/collate_api.py`, alongside
today's `collate()`.

```python
collate_files(
    input_files, output_dir, working_dir, unprocessed_dir, error_dir, label_fields, *,
    datatypes=(DicomSeries,), ignore_datatypes=(), source_roots=None, recursive=False,
    allow_unrecognised=(), dont_read_metadata=(),
    accession_uid_field=DEFAULT_ACCESSION_UID_FIELD,
    acquisition_id_field=DEFAULT_ACQUISITION_ID_FIELD,
    resource_field=DEFAULT_RESOURCE_FIELD, path_metadata=(), path_metadata_regex=(),
    metadata_tables=None, on_resource_clash="error", acquisition_field=None,
    constant_labels=None, store_type=None, copy_mode=hardlink_or_copy,
    collation_map=None, conversion_map=None, raise_errors=False,
) -> list[str]
```

- The ID-spec parameters take the steps' names (`accession_uid_field`, ...), not the
  old `collate()`'s (`accession_uid`, ...).
- Checks first, before anything is changed: `check_datatypes`, `plan_recursion`,
  `load_metadata_tables` and `merge_path_metadata`. Then `_create_run_directory(output_dir)`, the
  `make_run_uid` / `prepare_build_dir(exclusive=True)` loop, now shared with
  `collate()`.
- Then, in a `try`: `claim_input_files`, `collect_accessions`, `deliver_accessions` and
  `finish_claim(claimed, unprocessed_dir, failed, collected.ignored)`. Its
  `except Exception` calls `abandon_claim(claimed, error_dir, e)` and re-raises. A
  claim that raised partway is reloaded from its plan (`ClaimedFiles.load`) to be
  abandoned. Its `finally` calls `remove_build_dir(build_dir)`. An interrupt leaves the
  claim in the working directory.
- Returns the error messages. It doesn't log them: summarising is a CLI concern
  (`cli/runner.py`), so the CLI step calls `log_stage_summary` (see the [CLI](#cli) step of the Phase 1 record).
- Tests, in `sources/folder/tests/test_collate_files.py`, on small JSON trees:
  - a run that delivers, with a leftover moved to `unprocessed_dir`
  - an accession that can't be labelled, recorded as failed
  - a run that raises (an unrecognised file), whose claim goes to `error_dir`
  - `raise_errors=True`, which abandons the run
  - a claim that raises partway
  - the **race test** (see the race test below): files added to the input directory during
    a run stay there for the next run, which collates them
  - a clash of run UIDs, and every UID taken
  - `source_roots` set to the input directory, so its top-level entries are classified
    whole, as today
  - with `--recursive`, an ignored directory recorded as ignored
  - no input files, and a bad path-metadata pattern that changes nothing
- **Also fixed:** with `--recursive`, `expand_claimed_paths` now yields a directory that
  matches an ignored directory format, rather than skipping it. It is classified and
  dropped as ignored, so `finish_claim` records its files as `ignored` (found in C2).

##### C5. Port the `from_paths` tests

Status: **Done** (2026-11-26). The regression net, before anything is removed.

- **Both paths run the same tests.** `api/tests/collate/from_paths_port.py` holds
  `collect_like_from_paths`. It takes `from_paths`' arguments, plus a `working_dir`,
  then lists, claims and runs `collect_accessions`.
  - `model/tests/test_accession.py` and `api/tests/test_collate.py` each have a
    `collect` fixture parametrized over `from_paths` and `steps`.
  - The 16 tests that called `Accession.from_paths` call `collect` instead and keep
    their assertions, so each one checks that both paths agree. They all do.
  - The `patient_id` fixture uses the steps on a copy of the DICOM directory.
  - `test_recursive_collect_prunes_on_match` stays on `_recursive_collect` until it is
    removed. Its port is `test_expand_recursion_prunes_on_directory_datatypes`.
- **The DICOM tests of the folder `collate()` have `collate_files` counterparts**, in
  `sources/folder/tests/test_collate_files.py`. They check what changes: labelling and
  the delivered names.

  | Old `collate()` test | Counterpart |
  | --- | --- |
  | `test_collate_creates_pre_label_session_dir` | `test_dicom_delivered_labelled` |
  | `test_collate_output_reloadable_with_no_labelled_ids` | `test_dicom_delivered_reloads_with_labels` |
  | `test_collate_injects_session_metadata_from_table` | `test_dicom_accession_metadata_from_table` |
  | `test_collate_converts_directory_to_zip` | `test_dicom_directory_converted_to_zip` |
  | `test_collate_warns_when_hardlinks_unavailable` | `test_dicom_warns_when_hardlinks_unavailable` |
  | `test_collate_hashes_each_resource_once` | `test_dicom_hashes_each_resource_once` |
  | `test_collate_collects_errors_without_raising` | `test_no_input_files` |
  | `test_collate_unrecognised_file_raises_without_allow_unrecognised`, `..._allow_unrecognised_pattern_not_matching_still_raises` | `test_run_that_raises_is_moved_to_the_error_dir` |
  | `test_collate_allow_unrecognised_skips_matching_files` | `test_delivers_and_leaves_the_rest` |
  | `test_collate_ignore_datatypes_excludes_recognised_but_unwanted_files` | `test_recursive_ignored_directory_recorded_as_ignored`, `test_classify.py` |
  | `test_collate_without_ignore_datatypes_raises_on_recognised_extra_type` | `test_classify.py` (`classify_paths` raising) |
  | `test_collate_ignore_datatypes_contradicting_datatype_raises`, `test_collate_recursive_generic_directory_raises` | `test_classify.py` (`check_datatypes`, `plan_recursion`) |
  | `test_collate_makes_a_new_run_uid_on_a_clash` | `test_run_uid_clash_makes_another` |
  | `test_collate_creates_build_dir`, `test_collate_removes_build_dir_when_raising` | `test_delivers_and_leaves_the_rest`, `test_run_that_raises_is_moved_to_the_error_dir` |

##### Tests completed with the composites

- **The race test**: files are added to the input directory while a collation runs.
  Only the files listed at the start are collated, and the new ones stay for the next
  run. The claim's part is tested in `api/tests/collate/test_claim.py`; the end-to-end
  test, through `collate_files`, is
  `test_files_that_arrive_during_a_run_wait_for_the_next` in
  `sources/folder/tests/test_collate_files.py` (C4).
- **Ported tests**, keeping their assertions as the regression net (C5): the 15 calls
  to `Accession.from_paths` in `model/tests/test_accession.py` and the 2 in
  `api/tests/test_collate.py`, which now run on both `from_paths` and the steps.

#### Phase 1 combine

The accession combiner, moved from `ROADMAP.md` when it was done (2026-11-26). The dated
entries record its changes.

Status: **Done** (2026-11-26). The accession combiner, the second part of collate, in
`accessionflow/api/collate/combine.py` (steps) and `api/collate/composites.py` (the
composite). Wiring it into `collate folder`, with `--wait-period` as the quiet period,
is part of the CLI step (see [CLI](#cli) in the Phase 1 record).

**Run accessions** are what `collate_files` delivers: one accession per
project.subject.session per run, named `<labels>_<run_uid>`. The `output_dir` given to
`collate_files` is the run-accessions directory. Since every run's accessions have
their own names, collate never merges two runs' data. Only the combiner does.

**The quiet period.** A session's run accessions are combined once the newest of them
is older than the quiet period. The age comes from the time in the run UID
(`run_uid_time`, `helpers/run_uid.py`), not from file times, so a retried delivery
doesn't reset it.

**The combined accession** is named `<labels>_<primary_label>`. The caller gives
`primary_label` as a fixed string (e.g. `combined`): letters, digits and `-`, and not
in the form of a run UID. Its metadata records the run accessions it was combined from
(`__combined_from__`).

**Names.** A name such as `P.S.sess_combined` can't be told from a session label
`sess_combined` by the name alone, so the name is read with the labels every accession
saves in its metadata (`__labels__`):

- `split_name_suffix` (`helpers/run_uid.py`) splits off a run UID or a primary label.
- `Accession._labels_from_dirname` and `SessionListing.ids` (local and S3) use the
  saved labels. Names without them parse as before.
- `staging_dirname` joins a suffix that is a run UID or a valid primary label with `_`.
  Any other suffix is joined with `.`, as before.

**Merging.**

- **Resources:** every run accession's resources are added, oldest first, with
  `Accession.add_resource`. An identical resource (the same checksums) is kept once,
  and any other clash follows `on_resource_clash`.
- **Metadata:** the metadata each level holds of its own (e.g. from a metadata table)
  is carried over. Values collated from the level below are collated again. A key that
  two run accessions give different values is an error, as are different store types
  or fields.

**The steps:**

| # | Step | Kind |
| --- | --- | --- |
| – | `check_primary_label(primary_label)` | checks the arguments |
| 1 | `list_run_accessions(runs_dir) -> list[RunAccessionGroup]`: groups the run accessions by their labels, oldest first | batch |
| 2 | `select_quiet_groups(groups, quiet_period, now=None)` | batch |
| 3 | `create_run_directory(output_dir)` (`claim.py`, shared with `collate_files`) | batch |
| 4 | `combine_accessions(group, on_resource_clash="error") -> Accession` | **per group** |
| 5 | `deliver_combined(accession, group, build_dir, output_dir, primary_label, copy_mode=...) -> Path` | **per group** |
| 6 | `remove_run_accessions(group)` | **per group** |
| – | `abandon_group(group, error_dir, error, run_uid) -> Path`, for a group that fails | **per group** |
| 7 | `remove_build_dir` (`api/staging.py`) | batch |

- `RunAccessionGroup(name, run_dirs, newest)` is a frozen attrs record that pickles,
  and is the unit a flow maps over.
- **An existing combined accession is an error.** `deliver_combined` never changes an
  accession already in the output directory, so the group goes to the error directory.
  The exception is a retry: when the existing accession's `__combined_from__` names
  the same run accessions, an earlier attempt delivered it and crashed before
  `remove_run_accessions`. It is kept, and only the run accessions are removed.
- `abandon_group` moves the group's run accessions to `<error_dir>/<labels>_<run_uid>/`,
  where `run_uid` is the combine run's. It writes an `error.json` like `abandon_claim`
  (`write_error_record`).

**The composite** is `combine_run_accessions(runs_dir, output_dir, error_dir,
quiet_period, primary_label, *, on_resource_clash="error", copy_mode=...,
now=None, raise_errors=False) -> list[str]`.

- It checks the arguments, then lists and selects the groups. If none is quiet, it
  creates nothing.
- Otherwise it makes a build directory and runs steps 4–6 per group through
  `for_each_accession`, abandoning a group that fails. It removes the build directory
  in a `finally`.
- It returns the error messages for the caller to log.

**Races.** A run accession delivered while the combiner runs is either newer than the
quiet period, so its group isn't selected, or it arrived after the listing, so it is
left for the next combine.

**Tests:** `api/tests/collate/test_combine.py`, which makes run accessions with
`collate_files` on small JSON trees. The name handling is tested in
`helpers/tests/test_run_uid.py` and `model/tests/test_labels.py`.

#### Dated entries

- 2026-12-02, Phase 1d, S5: `attach` retired (see Removed, Deprecated and Staging
  layout). Tests: `cli/tests/test_attach_deprecated.py` is new; the attach tests in
  `helpers/tests/test_fields.py` and `model/tests/test_accession.py` are removed, and
  `test_session_select_resources` adds its raw-data files with `add_resource`; the
  `attach` row of `cli/tests/test_loop_interval.py` is removed; and
  `test_stage_and_upload` no longer runs `attach` (Phase 7 restores its raw data
  through `collate folder --secondary-*`).
- 2026-12-02, Phase 1d, S4: the secondary run selects before it claims.
  - New `MatchSecondaryFiles.select(input_files, source_roots, skeletons) ->
    list[Path]`: the input files some skeleton's glob selects, resolved as `act` does
    (a shared helper), over the real input.
  - `collate_secondary_accession_run` lists the skeletons and selects first, claiming
    only the selected files; with none selected it returns `[]` with no run reserved.
    Files no skeleton selects stay in the input, superseding S2 (unmatched files went
    to unprocessed) and S3 (late files did): see `ROADMAP.md`, Phase 1d, "Decided in
    S4".
  - New constant `SECONDARY_RUNS_NAME_DEFAULT = "__secondary_runs__"`, exported from
    `accessionflow.api.collate`.
  - Tests: `sources/folder/tests/test_collate_cli.py`,
    `sources/folder/tests/test_collate_secondary_accession_run.py`,
    `api/tests/test_combine_secondary_accession_api.py` and
    `api/tests/collate/test_secondary.py`. CLI: see Added and Changed.
- 2026-12-02, Phase 1d, S3: the secondary combiner.
  - New entry `api/combine_secondary_accession_api.py::combine_secondary_accession_runs(
    runs_dir, output_dir, error_dir, metadata_store, quiet_period, secondary_label, *,
    on_resource_clash="error", copy_mode=..., now=None, raise_errors=False) ->
    list[str]`, exported from `accessionflow.api`. It combines each quiet session's
    secondary accession runs into `<name>_<secondary_label>` in `output_dir`, then
    removes the session's copy in the metadata store, then the runs.
  - New step `RemoveMetadataSkeleton(metadata_store)` (`api/collate/combine.py`):
    `check_configuration` as `StoreMetadataSkeleton`; `act(delivered_dir, run_uid) ->
    Path | None` renames `<metadata_store>/<name>` aside into the store's
    `__build__/<run_uid>/` and deletes it, returning where it was, or None if there was
    no copy; `clean_up(run_uid)` removes the store's build directory.
  - New composite `combine_quiet_groups(runs_dir, output_dir, error_dir, quiet_period,
    label, after_delivery, *, ...)` (`api/collate/combine.py`): the body of
    `combine_primary_accession_runs`, which now calls it with `StoreMetadataSkeleton`,
    its behaviour unchanged; `combine_secondary_accession_runs` calls it with
    `RemoveMetadataSkeleton`.
  - Exported from `accessionflow.api.collate`: `RemoveMetadataSkeleton` and
    `combine_quiet_groups`. Decided: see `ROADMAP.md`, Phase 1d, "Decided in S3".
    Tests: `api/tests/test_combine_secondary_accession_api.py` (including the primary
    and secondary sides end to end) and `api/tests/collate/test_combine.py`. CLI
    unchanged.
- 2026-12-02, Phase 1d, S2: the secondary accession run collator.
  - New entry `sources/folder/api/collate_secondary_accession_run.py::
    collate_secondary_accession_run(input_files, output_dir, working_dir,
    unprocessed_dir, error_dir, metadata_store, datatype, glob, identity_pattern, *,
    source_roots=None, spaces_to_underscores=False, on_resource_clash="error",
    copy_mode=..., raise_errors=False) -> list[str]`, exported from
    `accessionflow.sources.folder.api`. It runs `ReserveRunUid`, `ClaimInputFiles`,
    `ListMetadataSkeletons`, `MatchSecondaryFiles`, `BuildSecondaryAccessionRuns`,
    `DeliverAccessionRuns` and `FinishClaim`, with every check first and the same
    clean-ups as `collate_primary_accession_run`, delivering `<name>_<run_uid>` to the
    secondary accession-runs directory (`output_dir`).
  - New step `BuildSecondaryAccessionRuns(on_resource_clash="error")`:
    `act(matches, skeletons, run_uid) -> SecondaryAccessionRuns` (`accessions`,
    `unbuilt` by claimed path with the reason, and `errors`). See `ROADMAP.md`, Phase
    1d, "Decided in S2", for what a run carries.
  - New step `DeliverAccessionRuns(output_dir, copy_mode=..., raise_errors=False)`:
    delivers accessions that are already labelled with `move_to_target`, returning the
    failures; `clean_up(run_uid)` removes the build directory.
  - `FinishClaim.act` takes `unmatched: Mapping[Path, str]`; such files are recorded in
    `unprocessed.json` with the reason `unmatched` and a `detail`, below `failed`.
  - `MatchedFile.acquisition_type` is `None` when the identity pattern has no `type`
    group (it was the acquisition ID).
  - Exported from `accessionflow.api.collate`: `BuildSecondaryAccessionRuns`,
    `DeliverAccessionRuns` and `SecondaryAccessionRuns`. Test helpers in
    `api/tests/collate/skeletons.py`. Tests:
    `sources/folder/tests/test_collate_secondary_accession_run.py`,
    `api/tests/collate/test_secondary.py` and `api/tests/collate/test_claim.py`. CLI
    unchanged.
- 2026-12-02, Phase 1d, S1: the secondary matching steps (`api/collate/secondary.py`,
  exported from `accessionflow.api.collate`).
  - `ListMetadataSkeletons(metadata_store)`: `check_configuration` refuses a missing
    store or one that isn't a directory (`check_metadata_store`, now shared with
    `StoreMetadataSkeleton` and exported); `act() -> list[Accession]` loads the
    skeletons `<metadata_store>/<name>`, sorted by name, skipping hidden and `__…__`
    entries, files and other names, and logging and skipping a skeleton that can't be
    loaded. An empty list if the store doesn't exist.
  - `MatchSecondaryFiles(datatype, glob, identity_pattern, spaces_to_underscores=False)`:
    `check_configuration` refuses an empty glob and an identity pattern that isn't a
    valid regular expression or lacks the `id` or `resource` group; `act(claimed,
    skeletons) -> SecondaryMatches`. For each skeleton the glob is filled from its
    metadata, then resolved against the run's input roots if relative, or the files'
    original paths if absolute, and run over the claimed copy. A file selected by
    exactly one skeleton, whose original path the identity pattern matches, and which
    is of the datatype, is matched; any other file is unmatched, with the reason. A
    skeleton whose metadata can't fill the glob is skipped, with a warning.
  - Result types `MatchedFile` (`claimed`, `original`, `fileset`, `acquisition_id`,
    `acquisition_type`, `resource`) and `SecondaryMatches` (`matched` by skeleton name,
    `unmatched` and `skipped`, each with the reason), both frozen and picklable.
  - New helpers in `helpers/attached_files.py`: `check_identity_pattern`, `fill_glob`
    and `identify_attached`. `Accession.attach_files` uses them, with its behaviour
    unchanged, except that `--spaces-to-underscores` no longer also changes the spaces
    in the primary files' directory names, which made such a glob match nothing.
  - Decided: see `ROADMAP.md`, Phase 1d, "Decided in S1". Tests:
    `api/tests/collate/test_secondary.py` and `helpers/tests/test_attached_files.py`.
    CLI unchanged.
- 2026-12-01, Phase 1c, P3: the metadata store.
  - `combine_primary_accession_runs(runs_dir, output_dir, error_dir, metadata_store,
    quiet_period, primary_label, *, ...)`: the new **required** `metadata_store`
    comes before `quiet_period`. For each group it runs combine, deliver, store the
    metadata, then remove the accession runs; a failure in any of them moves the
    group's accession runs to the error directory (`CombineAccessionRuns.clean_up`).
  - New step `StoreMetadataSkeleton(metadata_store)` (`api/collate/combine.py`,
    exported from `accessionflow.api.collate`). `check_configuration` refuses a
    missing store (`None`) or one that isn't a directory. `act(delivered_dir,
    run_uid) -> Path` copies the delivered accession's skeleton into
    `metadata_store/__build__/<run_uid>/<name>`, in the store so the rename is on one
    file system, then renames it to `metadata_store/<name>`, where the name is the hash
    of the labels alone. An earlier copy is renamed aside, the new one renamed in, then
    the old one removed, so a copy is never partial (if the rename in fails, the old
    one is put back). `clean_up(run_uid, error=None)` removes
    `metadata_store/__build__/<run_uid>`.
  - New model helper `Accession.copy_metadata_skeleton(session_dir, dest) -> Path`,
    next to `Accession.unlink`: copies (never hard-links) the skeleton that
    `unlink(keep_metadata=True)` leaves, i.e. the accession's and each acquisition's
    own files but no resource directories. A test checks that the two give the same
    files.
  - New constant `METADATA_STORE_NAME_DEFAULT = "__metadata_store__"`, exported from
    `accessionflow.api.collate`.
  - Decided: the skeleton holds the metadata files as they were saved, reserved keys
    included, and nothing else, until Phase 4 decides whether `attach` reads the store.
  - Tests: `model/tests/test_accession.py`, `api/tests/collate/test_combine.py`,
    `api/tests/test_combine_primary_accession_api.py` and
    `sources/folder/tests/test_collate_cli.py`. CLI: `--metadata-store` added (see
    Added).
- 2026-12-01, Phase 1c, P2: the combine entry is named for the primary accessions it
  combines: `api/combine_accession_api.py::combine_accession_runs` becomes
  `api/combine_primary_accession_api.py::combine_primary_accession_runs`, exported from
  `accessionflow.api`. Its arguments and behaviour are unchanged. Its tests are in
  `api/tests/test_combine_primary_accession_api.py`. CLI unchanged.
- 2026-12-01, Phase 1c, P1: the folder source's collate entry is named for the primary
  file source it collates, whose files carry enough metadata to label them:
  `sources/folder/api/collate_accession_run.py::collate_accession_run` becomes
  `sources/folder/api/collate_primary_accession_run.py::collate_primary_accession_run`,
  exported from `accessionflow.sources.folder.api`. Its arguments and behaviour are
  unchanged. Its tests are in
  `sources/folder/tests/test_collate_primary_accession_run.py`. CLI unchanged.

- 2026-12-01, Phase 1b, A4: the combine API entry, `combine_accession_runs`, moves
  from `api/collate/composites.py` to its own module,
  `accessionflow/api/combine_accession_api.py`, and is exported from
  `accessionflow.api`, beside `label` and the other stage entries. Its signature and
  behaviour are unchanged. The combine steps stay in `accessionflow.api.collate`. Its
  tests are in `api/tests/test_combine_accession_api.py`, the step tests stay in
  `api/tests/collate/test_combine.py`, and their shared helpers are in
  `api/tests/collate/runs.py`. No separate `combine` CLI stage (A4's open question).
  CLI unchanged.

- 2026-12-01, Phase 1b, A3: the combine steps are `Step` classes, in
  `accessionflow.api.collate` (`api/collate/combine.py`), each checked before anything
  is changed:
  - `ListAccessionRuns(runs_dir).act() -> list[AccessionRunGroup]`, replacing
    `list_accession_runs`
  - `SelectQuietGroups(quiet_period).act(groups, now=None)`, replacing
    `select_quiet_groups`; its check refuses a negative quiet period
  - `ReserveBuildDir(output_dir).act() -> (run_uid, build_dir)`, reserving the combine
    run's UID by its build directory; `clean_up(build_dir)` removes it
  - `CombineAccessionRuns(error_dir, on_resource_clash="error").act(group) ->
    Accession`, replacing `combine_accessions`; `clean_up(group, run_uid,
    error=None)` moves a group that failed to `<error_dir>/<name>_<run_uid>/`, as
    `abandon_group` did, and does nothing without an error, after an interrupt, or
    with the accession runs gone
  - `DeliverCombined(output_dir, primary_label, copy_mode).act(accession, group,
    build_dir) -> Path`, replacing `deliver_combined`; its check is
    `check_primary_label`
  - unchanged: `check_primary_label` and `remove_accession_runs` stay functions

  `combine_accession_runs` checks every step, then runs them with an `ExitStack` for
  the build directory and one per group for its clean-up. Its signature and
  behaviour are unchanged. Tests: `api/tests/collate/test_combine.py`. CLI unchanged.

- 2026-12-01, Phase 1b, A2: "accession run" throughout, with no change in behaviour:
  `RunAccessionGroup` becomes `AccessionRunGroup`, `list_run_accessions`
  `list_accession_runs`, `remove_run_accessions` `remove_accession_runs`, and
  `combine_run_accessions` `combine_accession_runs`, in `accessionflow.api.collate`.
  Docstrings, log and error messages follow. `RUNS_NAME_DEFAULT` (`__runs__`) and the
  `runs_dir` parameters keep their names.

- 2026-12-01, Phase 1b, A1: the folder source's collate entry, which processes one
  accession run, is renamed for what it does:
  `sources/folder/api/collate_api.py::collate` becomes
  `sources/folder/api/collate_accession_run.py::collate_accession_run`, exported from
  `accessionflow.sources.folder.api`. Its arguments and behaviour are unchanged. Its
  tests are in `sources/folder/tests/test_collate_accession_run.py`. CLI unchanged.

- 2026-11-30, Phase 1, Store-neutral labels, N5:
  - added, in `accessionflow.helpers.run_uid`: `staged_name(labels) -> str`,
    `split_staged_name(name) -> (name, suffix | None)`, `is_staged_name(name)`,
    `STAGED_LEVELS`, `STAGED_NAME_LENGTH` and `STAGED_NAME_RE`
  - changed: `Accession.name` is `staged_name(labels)`; `Accession.path` is the name
    (not the labels joined by ':'); `staging_dirname()` always joins a suffix with
    '_'; `Accession.load` and `from_metadata_yaml` require `__labels__` and a name
    that is their hash; `SessionListing.labels` raises `ValueError` without saved
    labels
  - changed: `list_run_accessions` groups by `split_staged_name`;
    `combine_accessions` raises `ValueError` for run accessions with different labels
  - removed: see Removed

- 2026-11-30, Phase 1, Store-neutral labels, N4:
  - added: `Accession.LABEL_LEVELS` (`("project", "subject", "session")`;
    `LEGACY_LABEL_LEVELS` is an alias), `Accession.resolve_labels(label_fields,
    constant_labels=None, missing_ids=None) -> dict[str, str]` and
    `Accession.describe_acquisitions(acquisition_field)`
  - added: `accessionflow.cli.label_command(data_store, *, label_options,
    resolve_labels, store_levels=False)`, replacing `make_label_command`; and, in
    `stores/folder/cli/label_cli.py`, `folder_level_options`, `folder_levels` and
    `check_level_names(level_names)`
  - changed: `Accession.label(label_fields, acquisition_field=None,
    constant_labels=None)` raises `ValueError` unless the levels are project, subject
    and session; `Store(name, title, multiple_resources=True)`;
    `Metadata.RESERVED_KEYS` drops `"__store_type__"`
  - removed: see Removed

- 2026-11-30, Phase 1, Store-neutral labels, N3:
  - added: `accessionflow.api.label_api.neutral_labels_from_levels(levels) ->
    dict[str, str]`, and `NEUTRAL_LEVELS`
  - added: `label(..., store_levels=False)`. When True, the label fields are a store's
    own levels: their labels are saved in `Accession.STORE_LEVELS_METADATA_KEY`
    (`"__store_levels__"`), and the accession is labelled with
    `neutral_labels_from_levels` of them
  - changed: `Metadata.RESERVED_KEYS` holds `"__store_levels__"`; the folder store's
    `accession_dir` builds the folders from it if an accession has it, otherwise from
    its labels

- 2026-11-28, Phase 1, Store-neutral labels, N2:
  - added: `accessionflow.stores.xnat.naming`: `xnat_ids(labels, name) -> XnatIds`
    (`project`, `subject`, `session`), raising `ValueError` for other levels, and
    `XNAT_LEVELS`
  - added: `XnatSessionListing.xnat_ids`, which `project_id`, `subject_id` and
    `session_id` now return the fields of; and `SessionListing.labels`, the saved
    labels, or a legacy session's directory-name IDs as project, subject and session
  - added: `accessionflow.stores.folder.layout.folder_path(labels, name) ->
    tuple[str, ...]`, which `accession_dir` uses
  - changed: `get_xnat_session(..., ids: XnatIds | None = None)`, by default named
    from the session's labels; `staged_resources(accession, staged_dir, store_dir)`
    takes the accession's folder (`accession_dir`) in place of the store's root
  - removed: the `store_type` refusals of `store_api.store` (XNAT) and
    `layout.load_labelled` (folder)

- 2026-11-27, Phase 1, Store-neutral labels, N1:
  - added, in `accessionflow.cli.label_options`: `neutral_label_options`, a decorator
    adding `--project`, `--subject`, `--session`, `--scan` and
    `--constant-project-id`; `neutral_labels(project, subject, session, scan,
    constant_project_id=None) -> LabelOptions`; and the constants `NEUTRAL_LEVELS` and
    `NEUTRAL_LABEL_DEFAULTS`
  - removed: the `store_type` argument of `assign_labels` and the folder `collate`,
    and `MoveAccessions`' `store_type` field. The accessions collate stages record no
    store type
  - removed: `store_label_options`' `collate` and `rename` arguments. It gives the
    options of `label <store>` only
  - changed: `combine_accessions` no longer compares the run accessions' store types

- 2026-11-27, Phase 1, constant labels as metadata:
  - added: `constant_label_fields(label_fields, constant_labels) -> (label_fields,
    constant_fields)`, which points each constant level at a field named after it and
    returns the fields to write. It raises `ValueError` for a constant that isn't a
    label level, which `MoveAccessions` checked before
  - added: `apply_constant_fields(filesets, constant_fields=None) -> list[FileSet]`
  - changed: `ApplyFilesetMetadata(..., constant_fields={})` writes the constant fields
    after the file-set tables. Its check rejects a constant field that is a column of
    an accession, acquisition or resource table
  - removed: `MoveAccessions`' `constant_labels` field, and `assign_labels`'
    `constant_labels` argument. They label from the metadata alone
  - unchanged: the folder `collate` takes `constant_labels`, keyed by level, and
    translates them with `constant_label_fields`

- 2026-11-27, Phase 1, `RecursionPlan` as the single source of truth for recursion:
  - changed: `RecursionPlan` gains `any_recursion`, its first field, which
    `plan_recursion` sets to its `recursive` argument. The plan is now
    `(any_recursion, recurse_into_dirs, ignore_datatypes)`; `recurse_into_dirs` is
    always False without recursion
  - changed: `expand_claimed_paths(claimed, datatypes, recursion)` no longer takes
    `recursive`: it reads `recursion.any_recursion`, so the plan and the flag can't
    disagree
  - changed: `BuildFilesets` makes the recursion plan in `act` rather than keeping it
    from its check. Its check still runs `plan_recursion`, so datatypes that can't be
    used with `recursive` fail before the claim. CLI unchanged

- 2026-11-27, Phase 1, step clean-up, directory ownership:
  - changed: `ReserveRunUid(working_dir).act() -> run_uid`, replacing
    `ReserveRunUid(output_dir).act() -> (run_uid, build_dir)`. It reserves the UID by
    creating the claim's run directory, `<working_dir>/<run_uid>/`, exclusively. Its
    `clean_up(run_uid, error=None)` removes that directory if it's empty, replacing
    `clean_up(build_dir)`
  - changed: `MoveAccessions.act(accessions, run_uid, claimed)`, replacing
    `act(accessions, build_dir, claimed)`. It creates the build directory itself
    (`prepare_build_dir`, reused on a retry), and its new `clean_up(run_uid,
    error=None)` removes it
  - added: `reserve_run_uid(parent_dir) -> (run_uid, run_dir)` in
    `accessionflow.api.collate`, which makes an unused UID by creating
    `parent_dir/<run_uid>` exclusively, retrying up to `RUN_UID_ATTEMPTS` times
  - added: `run_build_dir(output_dir, run_uid) -> Path` in `accessionflow.api.staging`
  - removed: `prepare_build_dir`'s `exclusive` argument. Use `reserve_run_uid`

- 2026-11-27, Phase 1, step clean-up:
  - added: `Step.clean_up(*args, error=None)`, which disposes of what `act` created
    once the run has ended, given the run data that names it and the run's error. It
    does nothing by default, needs no checked configuration, and can be called again
  - added: `Step.register_clean_up(stack, *args, **kwargs)`, which pushes the step's
    `clean_up` on an `ExitStack`, to be called with the run's error when it exits
  - added: `ReserveRunUid.clean_up(build_dir, error=None)`, which removes the build
    directory (`remove_build_dir`) whatever the error
  - changed: `ClaimInputFiles(working_dir, error_dir)` takes the error directory, a
    required field, and has `clean_up(run_uid, error=None)`. If `error` is an
    `Exception`, it finds the claim (`ClaimedFiles.find`) and moves it to
    `error_dir / run_uid` with `error.json`. Without an error, after an interrupt, or
    with no claim left in the working directory, it does nothing
  - removed: `AbandonClaim(error_dir).act(claimed, error)`

- 2026-11-27, Phase 1, added in `accessionflow.api.collate`, so that the layout of a
  claim in the processing area is defined in one place (`claim.py`), which
  `ClaimInputFiles`, `ClaimedFiles` and the folder `collate`'s failure handler all
  use:
  - `claim_run_dir(working_dir, run_uid) -> Path`: the run's claim directory,
    absolute
  - `has_claim_plan(run_dir) -> bool`: whether the claim's plan was written, i.e.
    whether it may have moved files
  - `ClaimedFiles.find(working_dir, run_uid) -> ClaimedFiles | None`: the claim of a
    run, e.g. one that raised partway, or None if it wrote no plan

- 2026-11-27, Phase 1, step classes:
  - added: `accessionflow.api.step.Step`, the base class of a step:
    `check_configuration()`, the private hooks `_check_configuration()` and
    `_require_checked()`, and the abstract `act(...)`
  - added, in `accessionflow.api.collate`, the eight step classes, each replacing a
    function:
    - `ReserveRunUid(output_dir).act() -> (run_uid, build_dir)`, replacing
      `create_run_directory(output_dir)`
    - `ClaimInputFiles(working_dir).act(input_files, run_uid, source_roots=None) -> ClaimedFiles`
    - `BuildFilesets(datatypes, ignore_datatypes=(), recursive=False, allow_unrecognised=()).act(claimed) -> ClassifiedFilesets`.
      Its check runs `check_datatypes` and `plan_recursion`, so `act` no longer takes
      a `RecursionPlan`
    - `ApplyFilesetMetadata(dont_read_metadata=(), path_metadata=(), path_metadata_regex=(), metadata_tables=()).act(filesets, claimed) -> list[FileSet]`.
      Its check runs `merge_path_metadata` and `load_metadata_tables`
    - `BuildAccessions(accession_uid_field, acquisition_id_field=(), resource_field=(), on_resource_clash="error", metadata_tables=()).act(filesets, run_uid=None) -> list[Accession]`
    - `MoveAccessions(output_dir, label_fields, *, acquisition_field, constant_labels, store_type, copy_mode, collation_map, conversion_map, raise_errors).act(accessions, build_dir, claimed) -> list[tuple[Accession, str]]`
    - `FinishClaim(unprocessed_dir).act(claimed, failed=(), ignored=()) -> list[Path]`
    - `AbandonClaim(error_dir).act(claimed, error) -> Path`
  - removed: the functions `create_run_directory`, `claim_input_files`,
    `build_filesets`, `apply_fileset_metadata`, `build_accessions`,
    `move_accessions`, `finish_claim` and `abandon_claim`. `check_datatypes`,
    `plan_recursion`, `merge_path_metadata`, `load_metadata_tables` and the smaller
    steps stay functions

- 2026-11-26, Phase 1, removals:
  - renamed: `accessionflow.sources.folder.api.collate_api.collate_files` is
    `accessionflow.sources.folder.api.collate`, with the same signature
  - removed: `Accession.from_paths`, `Accession.last_modified`, the old folder
    `collate(input_paths, ...)` and `accessionflow.api.save_accessions_to_dir` (see
    Removed)
  - changed: `RUN_UID_RE`, `split_run_uid` and `run_uid_time`
    (`accessionflow.helpers.run_uid`) recognise only `make_run_uid`'s form,
    `YYYYMMDDHHMMSS_<6 hex>`

- 2026-11-26, Phase 1, CLI, added in `accessionflow.api.collate`:
  - `list_source_roots(input_paths, input_files) -> list[Path]`
  - `RUNS_NAME_DEFAULT` (`__runs__`), `UNPROCESSED_NAME_DEFAULT` (`__unprocessed__`)
    and `ERROR_NAME_DEFAULT` (`__error__`)

- 2026-11-26, Phase 1, option converters, added in `accessionflow.helpers.arg_types`:
  - `collation_map_from(specs) -> dict[type[FileSet], FileSet.CopyCollation]`
  - `conversion_map_from(converts) -> dict[type[FileSet] | UnionType, tuple[type[FileSet], dict[str, Any]]]`
- 2026-11-26, Phase 1, Combine, added in `accessionflow.api.collate`:
  - `check_primary_label(primary_label) -> None`
  - `list_run_accessions(runs_dir) -> list[RunAccessionGroup]`
  - `select_quiet_groups(groups, quiet_period, now=None) -> list[RunAccessionGroup]`
  - `combine_accessions(group, on_resource_clash="error") -> Accession`
  - `deliver_combined(accession, group, build_dir, output_dir, primary_label, copy_mode=hardlink_or_copy) -> Path`
  - `remove_run_accessions(group) -> None`
  - `abandon_group(group, error_dir, error, run_uid) -> Path`
  - `combine_run_accessions(runs_dir, output_dir, error_dir, quiet_period, primary_label, *, on_resource_clash="error", copy_mode=hardlink_or_copy, now=None, raise_errors=False) -> list[str]`
  - `RunAccessionGroup(name, run_dirs, newest)`, `COMBINED_FROM_KEY`
  - moved: `create_run_directory(output_dir) -> tuple[str, Path]`; added:
    `write_error_record(directory, error) -> Path`, `RUN_UID_ATTEMPTS`
- 2026-11-26, Phase 1, the composites restructured, in `accessionflow.api.collate`:
  - added: `build_filesets(claimed, datatypes, recursion, *, recursive=False, allow_unrecognised=()) -> ClassifiedFilesets`
  - added: `apply_fileset_metadata(filesets, claimed, *, dont_read_metadata=(), path_metadata_regex=(), metadata_tables=()) -> list[FileSet]`
  - added: `build_accessions(filesets, *, accession_uid_field, acquisition_id_field=(), resource_field=(), on_resource_clash="error", run_uid=None, metadata_tables=()) -> list[Accession]`
  - added: `ClassifiedFilesets(filesets, ignored)`, a frozen attrs record that pickles
  - renamed: `deliver_accessions` to `move_accessions`, with the same signature
  - removed: `collect_accessions`, `CollectedAccessions`
- 2026-11-26, Phase 1, moved:
  - `merge_path_metadata(path_metadata=(), path_metadata_regex=()) -> list[PathMetadataRegex]`,
    to `accessionflow.api.collate` (`metadata.py`)
  - `path_metadata_pattern_to_regex(pattern) -> str`, to
    `accessionflow.helpers.path_pattern`
- 2026-11-26, Phase 1, composites step C4:
  - added, in `accessionflow.sources.folder.api.collate_api`:
    `collate_files(input_files, output_dir, working_dir, unprocessed_dir, error_dir, label_fields, *, datatypes=(DicomSeries,), ignore_datatypes=(), source_roots=None, recursive=False, allow_unrecognised=(), dont_read_metadata=(), accession_uid_field=..., acquisition_id_field=..., resource_field=..., path_metadata=(), path_metadata_regex=(), metadata_tables=None, on_resource_clash="error", acquisition_field=None, constant_labels=None, store_type=None, copy_mode=hardlink_or_copy, collation_map=None, conversion_map=None, raise_errors=False) -> list[str]`
  - changed: `expand_claimed_paths` yields the ignored directories it used to skip
- 2026-11-26, Phase 1, composites step C3, added in `accessionflow.api.collate`:
  - `deliver_accessions(accessions, build_dir, output_dir, claimed, label_fields, *, acquisition_field=None, constant_labels=None, store_type=None, copy_mode=hardlink_or_copy, collation_map=None, conversion_map=None, raise_errors=False) -> list[tuple[Accession, str]]`
- 2026-11-26, Phase 1, composites step C2, added in `accessionflow.api.collate`:
  - `collect_accessions(claimed, datatypes, recursion, *, accession_uid_field, recursive=False, allow_unrecognised=(), dont_read_metadata=(), path_metadata_regex=(), metadata_tables=(), acquisition_id_field=(), resource_field=(), on_resource_clash="error", run_uid=None) -> CollectedAccessions`
  - `CollectedAccessions(accessions, ignored)`, a frozen attrs record that pickles
- 2026-11-25, Phase 1, composites step C1, changed in `accessionflow.api.staging`:
  - `for_each_accession(accessions, step, desc, raise_errors=False, name_of=...) -> list[tuple[T, str]]`
- 2026-11-25, Phase 1, steps 6, 17 and 18:
  - added: `assign_labels(accession, label_fields, acquisition_field=None, constant_labels=None, store_type=None) -> Accession`
  - added: `move_to_target(accession, build_dir, output_dir, claimed, copy_mode=..., collation_map=None, conversion_map=None) -> Path`
  - removed: `stage_accession`
  - changed: `claim_input_files(input_files, working_dir, run_uid, source_roots=None)`,
    with `working_dir` renamed from `processing_dir`
- 2026-11-25, Phase 1, step 18:
  - changed: `finish_claim(claimed, unprocessed_dir, failed=(), ignored=()) -> list[Path]`
  - added: `abandon_claim(claimed, error_dir, error) -> Path`, `UNPROCESSED_MANIFEST`
    and `ERROR_MANIFEST`
- 2026-11-25, Phase 1, steps 4 and 5, changed:
  - `make_run_uid(now=None, rng=None) -> str`, which no longer takes the input files
  - `prepare_build_dir(output_dir, run_uid, exclusive=False) -> Path`
- 2026-11-25, Phase 1, step 0, changed in `accessionflow.api.collate`:
  - `list_input_files(input_paths, exclude_paths=(), metadata_table_paths=()) -> list[Path]`
- 2026-11-24, Phase 1, step 18:
  - added in `accessionflow.api.collate`: `finish_claim(claimed) -> list[Path]`
  - added in `accessionflow.api.staging`: `prune_empty_dirs(root) -> None`
- 2026-11-24, Phase 1, step 17, added in `accessionflow.api.collate`:
  - `save_to_build_dir(accession, build_dir, copy_mode=..., collation_map=None, conversion_map=None) -> Path`
  - `remove_claimed_files(accession, claimed) -> list[Path]`
  - `stage_accession(accession, build_dir, output_dir, claimed, copy_mode=..., collation_map=None, conversion_map=None) -> Path`
  - `STAGED_MARKER_SUFFIX`
- 2026-11-24, Phase 1, step 16, moved to `accessionflow.api.collate`:
  - `warn_if_hardlinks_unavailable(accessions, build_dir, copy_mode, conversion_map=None) -> list[Path]`,
    which returned `None` before
- 2026-11-24, Phase 1, step 15:
  - added in `accessionflow.api.collate`:
    `inject_accession_tables(accessions, metadata_tables=None) -> list[Accession]`
  - changed: `classify_paths` returns the file-sets sorted by path
- 2026-11-24, Phase 1, step 14, added in `accessionflow.api.collate`:
  - `resource_label_for(fileset, resource_field=()) -> tuple[str, bool]`
  - `acquisition_id_for(fileset, acquisition_id_field, resource_label) -> tuple[str, bool]`
  - `clash_hint_for(acquisition_derived, resource_derived) -> str | None`
  - `group_into_accessions(filesets, accession_uid_field, acquisition_id_field=(), resource_field=(), on_resource_clash="error", run_uid=None) -> list[Accession]`
- 2026-11-24, Phase 1, steps 3 and 13, added in `accessionflow.api.collate`:
  - `load_metadata_tables(metadata_tables=None) -> list[MetadataTable]`
  - `inject_fileset_tables(filesets, metadata_tables=None) -> list[FileSet]`
- 2026-11-24, Phase 1, step 11, added in `accessionflow.api.collate`:
  - `tag_fileset_types(filesets) -> list[FileSet]`
- 2026-11-24, Phase 1, step 10, added in `accessionflow.api.collate`:
  - `apply_path_metadata(filesets, path_metadata_regex=(), claimed=None) -> list[FileSet]`
- 2026-11-24, Phase 1, step 9, added in `accessionflow.api.collate`:
  - `drop_ignored_filesets(filesets, datatypes, ignore_datatypes=()) -> list[FileSet]`
- 2026-11-24, Phase 1, step 8, added in `accessionflow.api.collate`:
  - `disable_metadata_reading(filesets, dont_read_metadata=()) -> list[FileSet]`
- 2026-11-24, Phase 1, step 7:
  - added in `accessionflow.api.collate`:
    `classify_paths(fspaths, datatypes, ignore_datatypes=(), allow_unrecognised=()) -> list[FileSet]`
  - changed: `check_datatypes` raises `ValueError` if `datatypes` is empty
- 2026-11-24, Phase 1, step 6:
  - added in `accessionflow.api.collate`:
    `expand_claimed_paths(claimed, datatypes, recursion, recursive=False) -> list[Path]`,
    `CLAIMED_FILES_DIRNAME` and `ClaimedFiles.files_dir`
  - changed: `ClaimedFiles.original_of` covers directories, and raises `ValueError`
    for a path outside `files_dir`
- 2026-11-24, Phase 1, step 5:
  - added in `accessionflow.api.collate`:
    `claim_input_files(input_files, processing_dir, run_uid, source_roots=None) -> ClaimedFiles`,
    `ClaimedFiles` (with `claimed_roots`, `original_of` and `load`),
    `PROCESSING_NAME_DEFAULT` and `CLAIMED_MANIFEST`
  - added in `accessionflow.api.staging`: `check_run_uid(run_uid, purpose) -> None`
- 2026-11-24, Phase 1, steps 3, 4 and 18:
  - added in `accessionflow.api.collate`: `make_run_uid(input_files, now=None) -> str`
  - changed in `accessionflow.api.staging`: `prepare_build_dir(output_dir) -> Path` is
    now `prepare_build_dir(output_dir, run_uid) -> Path`, and returns the run's own
    directory, `output_dir / BUILD_NAME_DEFAULT / run_uid`
  - added in `accessionflow.api.staging`: `remove_build_dir(build_dir) -> list[Path]`
- 2026-11-24, Phase 1, step 2, added in `accessionflow.api.collate`:
  - `plan_recursion(datatypes, ignore_datatypes=(), recursive=False) -> RecursionPlan`
  - `RecursionPlan`, a `NamedTuple` of `(recurse_into_dirs, ignore_datatypes)`
- 2026-11-24, Phase 1, step 1, added in `accessionflow.api.collate`:
  - `check_datatypes(datatypes, ignore_datatypes=()) -> None`
- 2026-11-24, Phase 1, step 0, added in `accessionflow.api.collate`:
  - `list_input_files(input_paths, exclude_paths=()) -> list[Path]`

- 2026-11-24, Phase 0, added in `accessionflow.api.staging`:
  - `prepare_build_dir(output_dir) -> Path`
  - `move_into_place(saved_dir, output_dir, relpath) -> Path`
  - `for_each_accession(accessions, step, desc, raise_errors=False, name_of=...) -> list[str]`
  - `BUILD_NAME_DEFAULT`, moved from `accessionflow.api.collate_api`

### Staging layout

- 2026-12-02, Phase 1d, S5: the metadata-only `__metadata__/<name>.yaml` files in a
  staging directory, which `attach` read for accessions whose directories had been
  removed, are no longer read, and can be deleted. No need to drain.
- 2026-12-01, Phase 1c, P3: `collate folder` keeps a metadata-only copy of each
  combined accession in `OUTPUT_DIR/__metadata_store__/<name>/` (or `--metadata-store`),
  built in `__metadata_store__/__build__/<run_uid>/`. The later stages skip it, as a
  `__…__` directory. No need to drain.
- 2026-11-30, Phase 1, Store-neutral labels, N5: staged accessions are named
  `<hash>[_<suffix>]` instead of `<project>.<subject>.<session>[_<suffix>]`, and
  attach's metadata-only files `<hash>.yaml`; their labels must be in their metadata.
  Accessions staged by an earlier version can't be loaded: drain the queue before
  upgrading.
- 2026-11-30, Phase 1, Store-neutral labels, N4: `__store_type__` is no longer written,
  and is ignored when an accession is loaded. No need to drain.
- 2026-11-30, Phase 1, Store-neutral labels, N3: an accession labelled by
  `label folder` is named `<project>.<subject>.<session>` by the rule in Changed. With
  three levels that is the name it had before; with another number of levels it
  differs, e.g. `SYD.P01` becomes `SYD.P01.P01`. Its metadata holds
  `__store_levels__`. Accessions labelled by an earlier version have no
  `__store_levels__` and are stored as before, from their labels. No need to drain.
- 2026-11-27, Phase 1, step clean-up: a new collate run reserves its UID by creating
  its directory in the processing area, `<working_dir>/<run_uid>/`, instead of its
  build directory, `<output_dir>/__build__/<run_uid>/`, which is now created when the
  accessions are moved. A run with nothing to claim leaves an empty processing area
  (`__processing__`) behind, but no run directory. The combiner still reserves its UID
  by its build directory. No need to drain staged data. CLI unchanged.
- 2026-11-26, Phase 1, removals: `from_paths`' run-UID form, `<6 hex>YYYYMMDDHHMMSS`,
  is no longer recognised in a directory name. Unlabelled accessions staged by an
  earlier version (`_.<uid>`) are still labelled by `label`, and the names it gives
  them parse back from their saved labels. But a labelled accession named
  `<labels>_<6 hex>YYYYMMDDHHMMSS` by an earlier version, whose metadata doesn't record
  its labels, no longer loads correctly: the run UID is taken as part of its last
  label. Drain the labelled accessions staged by an earlier version before upgrading.
  PR: pending.
- 2026-11-26, Phase 1, CLI: `collate folder` uses the new layout. In OUTPUT_DIR (each
  directory can be moved with its option):
  - `__processing__/<run_uid>/`: a run's claimed files, under `files/`, with its plan,
    `claimed.json`. Removed at the end of the run, or moved to one of the next two.
  - `__unprocessed__/<run_uid>/`: the files a run didn't deliver, with
    `unprocessed.json`.
  - `__error__/<run_uid>/`: the files of a run that failed, and
    `__error__/<labels>_<run_uid>/`: the run accessions of an accession that couldn't be
    combined, each with `error.json`.
  - `__runs__/<labels>_<run_uid>/`: the run accessions, until they are combined.
  - `<labels>_combined/`: the combined accessions, which later stages read.
  Accessions staged by an earlier version (`_.<uid>`) are still read by `label`, so
  nothing needs draining. PR: pending.

- 2026-11-26, Phase 1, Combine: a combined accession is named
  `<labels>_<primary_label>` (e.g. `P.S.V1_combined`). Its `__METADATA__.json` records
  its run accessions under `__combined_from__`. The run accessions of a group that
  couldn't be combined go to `<error_dir>/<labels>_<run_uid>/` with an `error.json`.
  Not used until `collate folder` runs the combiner, so nothing needs draining. PR:
  pending.
- 2026-11-25, Phase 1: labelled accession directories are named `<labels>_<run_uid>`
  instead of `<labels>.<run_uid>`, by every stage that saves one. Directories named the
  old way still load (both run-UID forms and the legacy `-` delimiter), so nothing
  needs draining. PR: pending.
- 2026-11-25, Phase 1: a run directory with files left after staging is moved to
  `<unprocessed_dir>/<run_uid>/` (its `claimed.json`, an `unprocessed.json` giving why
  each file was left, and the files under `files/`), and the run directory of a run
  that raised after the claim to `<error_dir>/<run_uid>/`, with an `error.json`. Not
  used until the folder `collate()` claims its input, so nothing needs draining. PR:
  pending.
- 2026-11-25, Phase 1: the run directories in `__build__/` are named
  `YYYYMMDDHHMMSS_<6 random hex characters>` instead of a path hash followed by the
  time. Staged accession names still use `Accession.from_paths`' run UID until it is
  removed, and both forms parse, so nothing needs draining. PR: pending.
- 2026-11-24, Phase 1, step 17: `stage_accession` writes a transient
  `<accession dir>.staged` marker in the run's build directory between moving an
  accession into place and deleting its claimed files. It is removed straight after,
  with the build directory, so nothing needs draining. PR: pending.
- 2026-11-24, Phase 1, step 4: collate builds each run in its own
  `<output_dir>/__build__/<run_uid>/` instead of directly in `__build__/`, and removes
  it at the end of the run. A directory left there holds what a failed save left
  behind. The staged accession directories don't change, so nothing needs to be
  drained before upgrading. PR: pending.

## Phase 1: Collate, core and folder source

Moved from [`ROADMAP.md`](ROADMAP.md) when Phase 1 was done (2026-11-30), as the record
of its design and its items. The entries above record each change as it was made.

Status: **Done** (2026-11-30), recorded in the entries above (Step API):
the step functions (steps 0–20), the three design changes made since ("Phase 1 design
records"), the composites (C1–C5), the accession combiner, the option converters, the
CLI, the removals, the tests, the step classes and their clean-up, and the
store-neutral labels (N1–N6). Collate is split into two parts:

1. **Collate runs into run accessions.** Each run delivers the accessions it formed
   from the files it claimed, labelled with a project, subject and session and named
   `<hash of the labels>_<run_uid>` (`run_uid` is `YYYYMMDDHHMMSS_<6 hex>`). This is
   the folder `collate`.
2. **The accession combiner** ([Combine](#combine)). When a project.subject.session has
   had no new run accession for a given time, it combines that session's run
   accessions into a single accession and writes it to the output directory.

Nothing is left: [Store-neutral labels](#store-neutral-labels) (N1–N6) is done, so
Phase 2 can release the step API.

The call chain before the CLI step was:

1. the `collate folder` command, `sources/folder/cli/collate_cli.py::collate_cmd`
2. `sources/folder/api/collate_api.py::collate()`
3. `Accession.from_paths()` (`model/accession.py:792-1129`)
4. `api/collate_api.py::save_accessions_to_dir()` (`api/collate_api.py:18-119`)

Since the CLI step, `collate_cmd` calls `list_input_files`, the folder `collate` (named
`collate_files` until the removals step) and `combine_run_accessions`. The removals
step deleted 2–4.

### The input model

The directory that collate reads from is written to all the time by external sources.
Before Phase 1, `Accession.from_paths` listed it with directory listings and globs, and
then read and copied the files it found while new files kept arriving and others were
still being written. To stop these races, Phase 1 changes what collate works on:

- **The API is given the files to collate**, as `input_files: list[pathlib.Path]`, not
  directories or glob patterns. Choosing the files is the caller's job: the CLI does it
  with `list_input_files` (step 0), and the flows repository can do the same.
- **The first step moves those files into a processing area**,
  `<output_dir>/__processing__/<run_uid>/`, which only this collation writes to. Every
  later step works on that fixed, known set of files. Later stages don't see the
  processing area, because `list_session_dirs` (`helpers/remotes.py:554`) skips
  directories whose names start with `__`.
- **No wait period in collate.** `wait_period` was there to tell whether an accession
  had finished arriving. Collate no longer waits: each run delivers what has arrived as
  a run accession. Telling whether an accession is complete is the combiner's quiet
  period (see [Combine](#combine)), so `is_settled` and `select_settled` aren't
  needed.
- **Run accessions and combined accessions are kept apart.** Collate delivers its run
  accessions to a run-accessions directory, and the combiner writes the combined
  accessions to the output directory, which later stages read. The proposed default for
  the run-accessions directory is `<output_dir>/__runs__`. Later stages don't see it,
  because `list_session_dirs` skips directories whose names start with `__`.
- **Collated files are always consumed.** Once an accession is staged, its files are
  deleted from the processing area. The API has no `unlink_source` argument.

The CLI keeps its interface (see [CLI](#cli)). `--wait-period` becomes the combiner's
quiet period, and `--unlink-source` becomes a deprecated option that has no effect.

### Steps

Status: **Done**. The 20 steps, their run order and the composites that group them are
recorded in [`CHANGELOG.md`](CHANGELOG.md) (Step API, "Phase 1 collate steps").

### Interim state

Status: **Done** (2026-11-26). The stopgaps kept while the old path ran went with the
removals (see [Removed](#removals)).

### Composites

Status: **Done** (2026-11-26). The composites, built in steps C1–C5, are recorded in
[`CHANGELOG.md`](CHANGELOG.md) (Step API, "Phase 1 composites"): the four composites in
`api/collate/composites.py`, each one stage of a run (`build_filesets`: steps 7–9,
`apply_fileset_metadata`: 10–13, `build_accessions`: 14–15, `move_accessions`: 16–18,
since made [step classes](#step-classes)),
and the folder composite `collate_files` in `sources/folder/api/collate_api.py`,
alongside today's `collate()`. The tests of `from_paths` and of the old `collate()` have
been ported to them, as the regression net.

The [CLI](#cli) step switched `collate folder` to `list_input_files` and
`collate_files`, and the removals step deleted `from_paths`, the old `collate()` and
`api/collate_api.py`, and renamed `collate_files` to `collate` (see
[Removed](#removals)).

### Combine

Status: **Done** (2026-11-26). The accession combiner, the second part of collate, is
recorded in [`CHANGELOG.md`](CHANGELOG.md) (Step API, "Phase 1 combine"): the steps in
`api/collate/combine.py`, the composite `combine_run_accessions`, and the names
`<labels>_<primary_label>`. Wiring it into `collate folder`, with `--wait-period` as
the quiet period, is part of the [CLI](#cli) step.

### Option converters

Status: **Done** (2026-11-26). `collation_map_from(specs)` and
`conversion_map_from(converts)` in `accessionflow/helpers/arg_types.py` turn the values
of `--collate-resources` and `--convert` into the `collation_map` and `conversion_map`
API arguments. They replaced the inline dict comprehensions in
`sources/folder/cli/collate_cli.py` and `sources/orthanc/cli/collate_cli.py`, and the
flows repository can use them to build the same arguments from its own parameters.
Recorded in [`CHANGELOG.md`](CHANGELOG.md).

### CLI

Status: **Done** (2026-11-26), recorded in [`CHANGELOG.md`](CHANGELOG.md) (Added,
Changed and Staging layout). `collate folder` lists the input files on every run, and
calls `collate_files`, which delivers labelled run accessions to the run-accessions
directory, and then `combine_run_accessions`, which delivers the combined accessions to
OUTPUT_DIR, with `--wait-period` as the quiet period. It keeps its arguments, options
and environment variables, which the CLI contract snapshot checks. The decisions:

- **`--store`** (by default `xnat`) chooses the store the accessions are labelled for.
  `collate folder` has every installed store's label options, with the same names and
  environment variables as `label <store>` (built by `cli/label_options.py`), except
  that the folder store's `--acquisition` is `--folder-acquisition`, since
  `--acquisition` is already the acquisition ID. **Replaced by
  [Store-neutral labels](#store-neutral-labels), N1**: these options were never
  released, and collate will label project, subject and session only.
- **`--primary-label`** (by default `combined`) names the combined accessions,
  `<labels>_<primary_label>`.
- **`--runs-dir`, `--working-dir`, `--unprocessed-dir` and `--error-dir`** default to
  `__runs__`, `__processing__`, `__unprocessed__` and `__error__` in OUTPUT_DIR.
- **The `label` command** stays accepted. It is deprecated (principle 11) once every
  source labels in collate: the Orthanc source does in Phase 3.

### Removals

Status: **Done** (2026-11-26), recorded in [`CHANGELOG.md`](CHANGELOG.md) (Removed,
Changed and Staging layout): `Accession.from_paths`, `Accession.last_modified`, the old
folder `collate()`, `api/collate_api.py` and `from_paths`' run-UID form. The folder
`collate_files` is renamed `collate`. The tests that ran on both `from_paths` and the
steps run on the steps, in `api/tests/collate/test_collect.py`. `MIGRATING.md:293` is
updated in Phase 10.

### Staging layout changes

Status: **Done** (2026-11-26), recorded in [`CHANGELOG.md`](CHANGELOG.md) (Staging
layout) with the CLI step.

### Tests

- **CLI contract snapshot**: done (2026-11-26), `cli/tests/test_cli_contract.py`, of
  `collate folder`, `collate orthanc`, `label xnat` and `label folder`. Later phases
  extend the snapshot to their commands.
- **The tests of `_recursive_collect` and `_datatype_resource_label`**: done with the
  removals (2026-11-26). `_recursive_collect`'s was dropped, since it is ported as
  `test_expand_recursion_prunes_on_directory_datatypes`, and
  `_datatype_resource_label`'s moved to `api/tests/collate/test_group.py`.
- **Tests that change because the behaviour changes**:
  - done with the CLI step (2026-11-26): `cli/tests/test_cli.py::test_stage_wait_period`
    is rewritten, the collate runs in `test_cli.py` give the label options, and
    `test_label_missing_id_field_collects_error` became
    `test_collate_missing_label_field_collects_error` (see `CHANGELOG.md`, Changed).
  - tests that collate the same input more than once, or reuse it after collating it,
    now find it consumed: done with the removals (2026-11-26). The tests that collect
    from a module-scoped DICOM directory (`api/tests/collate/test_collect.py`,
    `api/tests/test_label.py`) copy it into their own `tmp_path` first.
- **Unchanged otherwise**: done (2026-11-26). `cli/tests/test_collate_commands.py`,
  `sources/orthanc/tests/test_orthanc_cli.py` and the rest of `cli/tests/test_cli.py`
  pass with their assertions as they were: the filtered full suite after the removals
  gave 1078 passed, 101 deselected (the XNAT server and deidentify tests), in 9
  minutes. `cli/tests/test_loop_interval.py` follows the folder command onto
  `collate` and `run_on_interval`'s logger. `real-tests/uq_acemid_collate.py` gives
  `collate folder` the label options that `real-tests/uq_acemid_label.py` gave
  `label`, and collates a hard-linked copy of its input, since collate consumes it.
  `uq_acemid_label.py` is deleted. The USyd scripts, which had stopped importing, run
  on today's commands, and `usyd_transfer.py` is deleted, since its command was
  removed (see `CHANGELOG.md`, Changed). The XNAT server and deidentify tests in
  `cli/tests/test_cli.py` are left for Phase 7.

### Step classes

Status: **Done** (2026-11-27), recorded in [`CHANGELOG.md`](CHANGELOG.md) (Step API and
Changed). Each step of a run checks its configuration and then acts on the run's data,
so the steps are classes on the base class `Step` (`accessionflow/api/step.py`, design
principle 12):

| Step class | Was |
| --- | --- |
| `ReserveRunUid` | `create_run_directory`. Since [Step clean-up](#step-clean-up), it reserves the UID in the working directory |
| `ClaimInputFiles` | `claim_input_files` |
| `BuildFilesets` | `build_filesets`, with `check_datatypes` and `plan_recursion` as its check |
| `ApplyFilesetMetadata` | `apply_fileset_metadata`, with `merge_path_metadata` and `load_metadata_tables` as its check. It also writes the constant labels to the metadata (`constant_fields`) |
| `BuildAccessions` | `build_accessions`, with `load_metadata_tables` as its check |
| `MoveAccessions` | `move_accessions`, which now checks the label levels before any accession is delivered. It labels from the metadata alone: the constant labels are metadata fields, written by `ApplyFilesetMetadata` |
| `FinishClaim` | `finish_claim` |
| `AbandonClaim` | `abandon_claim`. Folded into `ClaimInputFiles.clean_up` by [Step clean-up](#step-clean-up) |

The folder `collate` makes the eight steps, checks every one, and then runs them. The
combiner's steps are still functions. It used `ReserveRunUid` until
[Step clean-up](#step-clean-up), and now reserves its UID with `reserve_run_uid`.

### Step clean-up

Status: **Done** (2026-11-27), recorded in [`CHANGELOG.md`](CHANGELOG.md) (Step API,
Changed and Removed). The composites cleaned up ad hoc: the folder `collate` abandoned
the claim in an `except`, with a special case for a claim that raised part way, and
removed the build directory in a `finally`, which the combiner repeated. Now:

- `Step.clean_up(..., error=None)` disposes of what `act` created, given the run data
  that names it and the run's error. It does nothing by default.
- The composite registers each step's clean-up on a `contextlib.ExitStack` with
  `Step.register_clean_up` as the step acts: before `act` when the clean-up's
  arguments are known by then, so an `act` that raises part way is cleaned up too.
  Every step is registered, including those whose clean-up does nothing, so a step
  that gains one needs no change to the composites.
- Each directory belongs to the step that uses it:
  - `ReserveRunUid(working_dir)` reserves the run's UID by creating the claim's run
    directory, `<working_dir>/<run_uid>/`, exclusively (`reserve_run_uid`). Its
    `clean_up(run_uid)` removes the directory if it's left empty.
  - `MoveAccessions.act(accessions, run_uid, claimed)` creates the build directory,
    `<output_dir>/__build__/<run_uid>/`, and its `clean_up(run_uid)` removes it.
- `ClaimInputFiles(working_dir, error_dir).clean_up(run_uid)` moves a claim to the
  error directory if the run raised an `Exception`, finding it from its plan.
  `AbandonClaim` is removed.

The stack runs the clean-ups in reverse order, and one that raises doesn't stop the
others. The combiner reserves its UID by creating its build directory with
`reserve_run_uid`, and removes it with a callback on its stack. Its per-group
`abandon_group` stays in its group function until its
steps are classes.

### Store-neutral labels

Status: **Done** (2026-11-30): N1 to N6.

Since the [CLI](#cli) step, collate labels the accessions for a store. `collate folder`
takes `--store` and every installed store's label options, and the accessions carry the
store's names:

- **The labels are keyed by the store's levels:** XNAT's project, subject and session,
  or the folder store's arbitrary `--level`s.
- **The accession records a `store_type`,** and the stores and the combiner refuse an
  accession labelled for another store.

That is premature at collate. Every field the names are made from is in the
accession's metadata. A store-neutral project, subject and session identify an
accession through every stage, and each store can build its own naming from the labels
and the metadata at the start of the store stage. So collate needs to know about
project, subject and session, and nothing about stores.

The subject and session are often a patient ID and an accession number, which are
personal health information. So the staged name isn't the labels themselves, as
`<project>.<subject>.<session>`, but a hash of them. The accessions of one session
still share a name, and the name puts no PHI in directory listings, logs or error
messages.

Already in place (2026-11-27): a constant label is written to the accession's metadata
as a field named after its level, e.g. `project`, by `ApplyFilesetMetadata`
(`constant_label_fields`), and `MoveAccessions` labels from the metadata alone. So a
staged accession's directory name always matches its saved metadata.

**The model.**

- Every staged accession is labelled with the same three levels, `project`, `subject`
  and `session`, whatever store it is going to. The labels are kept in its saved
  metadata (`__labels__`), the only place they are read from.
- **Its name is a hash of the labels.**
  - Its directory is `<name>_<suffix>`. `<name>` is the first 16 hex characters of the
    SHA-256 of the UTF-8 `<project>.<subject>.<session>`, made from the labels as
    escaped by `Accession.label`. A label holds no `.`, so the joined string is
    unambiguous.
  - The suffix is the run UID, or a combined accession's primary label, as now.
  - The same three labels always give the same name. So the run accessions of one
    session share a name, and the combiner groups them as now.
  - 16 hex characters are 64 bits, so a collision is negligible at any realistic
    number of sessions. One would merge two sessions in the combiner, so the combiner
    refuses a group whose saved labels differ.
  - **Limit:** the hash has no key, so a guessable subject or session (e.g. a short
    patient ID) can be recovered by hashing candidates. The name keeps PHI out of
    plain sight; it doesn't anonymise.
- Its acquisitions keep their store-neutral descriptions, resolved in collate with
  `--scan` (by default `SeriesDescription`). The staging layout is unchanged.
- It no longer records a `store_type`.
- Each store turns the three labels, and the accession's metadata, into its own naming
  at the start of the store stage:
  - XNAT uses them as its project, subject and session.
  - The folder store deposits `<root>/<project>/<subject>/<session>/...`, or the
    hierarchy a deprecated `label folder --level` asked for, built from the
    accession's metadata.

**Steps.** Each one is reviewed and recorded on its own, and leaves the tests passing:

- **N1. Collate labels project, subject and session only.** Done (2026-11-27),
  recorded in [`CHANGELOG.md`](CHANGELOG.md) (Changed, Removed and Step API).
  - In `collate folder`, the options the CLI step added are removed: `--store`, the
    folder store's `--level`, `--constant-label` and `--folder-acquisition`. They were
    never released. So is the per-store generation and refusal of options in
    `sources/folder/cli/collate_cli.py`.
  - Fixed options take their place, with the names and environment variables of
    `label xnat`: `--project`, `--subject` and `--session` (by default
    `StudyComments`, `PatientID` and `AccessionNumber`), `--scan` (by default
    `SeriesDescription`) and `--constant-project-id`.
  - `cli/label_options.py` loses what it had only for `collate folder` (the
    `collate` and `rename` arguments of `store_label_options`) and gains the fixed
    set (`neutral_label_options`, `neutral_labels`). The per-store options stay for
    `label <store>` until N3 and N4.
  - `store_type` leaves `assign_labels`, `MoveAccessions` and the folder `collate`,
    and the combiner no longer compares it.
  - The contract snapshot's `ADDED` set for `collate folder` shrinks to match. No
    released parameter changes.
- **N2. The store stage names the accession.** Done (2026-11-28), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Changed and Step API). The steps are
  `stores/xnat/naming.py::xnat_ids` (used through `XnatSessionListing.xnat_ids` and
  by `upload`) and `stores/folder/layout.py::folder_path` (through `accession_dir`).
  - Each store gets a step, run first for each accession, that gives the accession's
    name in the store:
    - XNAT: its project, subject and session.
    - Folder: the path of its folders, by default `<project>/<subject>/<session>`.
  - `store` and `check-store` use the step for both stores, so the two always agree.
  - The `store_type` refusals in `stores/xnat/api/store_api.py` and
    `stores/folder/layout.py` go.
- **N3. `label <store>` becomes store-neutral.** Done (2026-11-30), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Deprecated, Changed, Step API and Staging layout).
  `label(store_levels=True)` saves the *resolved* labels of the levels, not the
  level specs, in `__store_levels__`, so a missing field still sends the accession to
  `__invalid__` at label time; `stores/folder/layout.py::accession_dir` builds the
  folders from them.
  - `label xnat` keeps its options, and labels project, subject and session.
  - `label folder --level NAME FIELD ...`, `--constant-label` and `--acquisition`
    (released in v0.20.5) stay accepted, with a deprecation warning (principle 11).
    The levels and constants are saved in the accession's metadata, not as its labels,
    and N2's folder step builds the hierarchy from them and the accession's metadata.
  - For the project, subject and session `label folder` gives, see the open questions
    below.
- **N4. The model has fixed levels.** Done (2026-11-30), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Changed, Removed, Step API and Staging layout).
  `Accession.label` refuses other levels; `Accession.resolve_labels` resolves any
  levels without assigning them, for `label folder`. An accession saved with other
  levels by an earlier version still loads. Each label command is built with
  `cli/label_cli.py::label_command(STORE, label_options=, resolve_labels=)`. The
  deidentify change is unverified until [Phase 7](ROADMAP.md#phase-7-deidentify).
  - `Accession.labels` holds exactly project, subject and session, and
    `Accession.label` checks this.
  - `store_type` and the writing of `__store_type__` go. An accession saved by an
    earlier version still loads, and its `__store_type__` is ignored.
  - `Store.labels` and `Store.acquisition` (`model/store.py`), and the per-store label
    commands built from them (`cli/label_cli.py::make_label_command`), give way to
    what each store needs at the store stage.
  - Deidentify selects recipes by the project label, which it does today through the
    first label (`api/deidentify_api.py`).
- **N5. Staged names are hashes.** Done (2026-11-30), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Changed, Removed, Step API and Staging layout).
  Settled in its review:
  - **No backward compatibility:** accessions are short-lived and the queue is cleared
    before migrating, so `Accession.load` accepts only `<hash>[_<suffix>]` names and
    reads the labels from `__labels__`, which it requires; the name must be the hash
    of them. `_labels_from_dirname`, `LEGACY_LABEL_LEVELS` and `SessionListing.ids`
    went.
  - **The logs:** everything that names an accession uses its hashed name, including
    `Accession.path` (so acquisition and resource paths too). Messages about objects
    in a store (the XNAT IDs it creates, the folder path it deposits to) still name
    them from the labels.
  - **Session-only uploads:** `upload` tells a staged accession from a session-only
    directory by the name's shape (`is_staged_name`), not by a '.' in it.
  - The labels are checked in `combine_accessions` (which loads the run accessions),
    not in `list_run_accessions`.
  - `Accession.name` and `staging_dirname()` give the hash of the three labels
    (see the model above).
  - `Accession.load` takes the labels from the saved metadata only, so a name is no
    longer parsed into labels (`_labels_from_dirname`).
  - `list_run_accessions` groups the run accessions by their name before the suffix,
    and checks that the saved labels in a group agree.
  - The log and error messages of collate, combine and the later stages name an
    accession by its hashed name, never by its labels. That includes the unprocessed
    and error manifests and `for_each_accession`'s messages.
  - A [`CHANGELOG.md`](CHANGELOG.md) Staging layout entry: names change from
    `<labels>_<suffix>` to `<hash>_<suffix>`. Data staged by an earlier version must
    be drained before upgrading.
- **N6. Docs and the staging layout.** Done (2026-11-30), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Changed). Settled in its review: no helper or CLI
  command prints a name; the docs show how to find an accession by the `__labels__` in
  its metadata (grep, jq) or with `staged_name` (`concepts-finding-by-labels`). The
  quick start and the README were rewritten too: `collate folder` labels, and the
  staged accessions are stored with no label step.
  - The user docs: `docs/source/concepts.rst`, `docs/source/stages/label.rst`,
    `docs/source/sources/folder.rst` and the folder store's page. They explain the
    hashed name, and how to find an accession by its labels.
  - The Staging layout entry for accessions labelled by an earlier `label folder` is
    covered by N5's: everything staged by an earlier version must be drained before
    upgrading.
  - `MIGRATING.md` is updated in Phase 10.

**Open questions**, each settled in the step named:

- **N3 (settled, (b)):** what project, subject and session does a deprecated
  `label folder --level ...` give an accession? Its first level is the project, its
  last the session, and the ones in between, joined by `-`, the subject; with one
  level it is all three, with two the subject is the session
  (`api/label_api.py::neutral_labels_from_levels`). So `--level` stays required, the
  CLI contract is unchanged, and deidentify keeps selecting recipes by the first
  level. The candidates were: Recipes are selected by the project,
  so this matters to `deidentify`. Two candidates:
  - (a) its own `--project`, `--subject` and `--session` options, added to it, with
    the XNAT defaults
  - (b) its first level as the project, its last as the session, and the levels in
    between joined as the subject
- **N2 (settled):** the folder step doesn't escape a label that isn't a valid folder
  name (empty, `.`, `..`, or holding `/` or `\`); it refuses it, so the store's
  folders always match the labels. Labels made from metadata are already escaped by
  `IDSpec.get_value`, so only a constant label can be refused.
- **N5 (settled):** no store's own naming needs the hashed name: XNAT and the folder
  store name an accession from its labels (`xnat_ids`, `folder_path`).

### Phase 0 helpers in collate

Phase 0 added shared helpers that no stage uses yet. Each stage starts using them in its
own phase, starting with collate in Phase 1:

- in its API, `prepare_build_dir`, `move_into_place` and `for_each_accession` from
  `accessionflow/api/staging.py`
- in its CLI command, `run_on_interval` and `log_stage_summary` from
  `accessionflow/cli/runner.py`, keeping `cli/tests/test_loop_interval.py` green

## Phase 1b: Accession runs and the combine API

Moved from [`ROADMAP.md`](ROADMAP.md) when Phase 1b was done (2026-12-01), as the record
of its design and its steps. The entries above record each change as it was made.

Status: **Done** (2026-12-01): A1 to A5.

Collate has two parts: a run of one batch of files into **accession runs**, each
delivered to the accession-runs directory as `<name>_<run_uid>`; and **combining** the
accession runs of each session, once no new one has arrived for a quiet period, into one
accession in the output directory, `<name>_<primary_label>`. Today the first is the
folder source's `sources/folder/api/collate_api.py::collate()`, and the second is
`combine_run_accessions`, a composite tucked into `api/collate/composites.py` and built
from plain functions in `api/collate/combine.py`, under the name "run accessions". This
step gives each part its own API entry, named for what it does, makes the combine steps
`Step` classes like the collate steps (principle 12), and names them consistently,
"accession run". Phase 2 then hands off both entries.

Decided when it was planned:

- Only the folder source's `collate_api.py` is renamed. Orthanc's is renamed in Phase 3,
  when it moves onto the same steps.
- The combine entry is in the core, `accessionflow/api/`, since combining is
  source-agnostic: it reads the accession-runs directory, which another source can
  deliver to.
- "Accession run" is used throughout, but the `__runs__` directory
  (`RUNS_NAME_DEFAULT`), `--runs-dir` and `ACFLOW_RUNS_DIR` keep their names (CLI
  contract, principle 11).

**Steps.** Each one is reviewed and recorded on its own, and leaves the tests passing:

- **A1. Rename the folder collate entry.** Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Removed and Step API).
  `sources/folder/api/collate_api.py` becomes `collate_accession_run.py`, and its
  `collate()` becomes `collate_accession_run()`. `sources/folder/api/__init__.py`, the
  folder `collate_cli.py`, the tests that import it (e.g.
  `sources/folder/tests/test_collate.py`), the docstrings that cite it,
  `docs/source/reference/api.rst` and the comment in `api/label_api.py` follow.
  Orthanc's `collate_api.py` is unchanged until Phase 3.
- **A2. "Accession run" throughout.** Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Changed, Removed and Step API).
  `RunAccessionGroup` becomes `AccessionRunGroup`,
  `list_run_accessions` `list_accession_runs`, `remove_run_accessions`
  `remove_accession_runs`, and `combine_run_accessions` `combine_accession_runs`.
  Docstrings, log messages, the help of `collate folder` (`--runs-dir`,
  `--wait-period`) and the user docs say "accession run". The CLI contract test must
  still pass.
- **A3. The combine steps as `Step` classes** (`api/collate/combine.py`), each checking
  its configuration before anything is changed. Done (2026-12-01), recorded in
  [`CHANGELOG.md`](CHANGELOG.md) (Removed and Step API). The composite in
  `api/collate/composites.py` already uses them, with the `ExitStack` pattern, for A4
  to move:
  - `ListAccessionRuns(runs_dir)`: `act() -> list[AccessionRunGroup]` (today's
    `list_accession_runs`)
  - `SelectQuietGroups(quiet_period)`: its check refuses a negative quiet period;
    `act(groups, now=None)`
  - `ReserveBuildDir(output_dir)`: `act() -> (run_uid, build_dir)`, reserving the
    combine run's UID by its build directory (`reserve_run_uid`); `clean_up(build_dir)`
    removes it (`remove_build_dir`)
  - `CombineAccessionRuns(on_resource_clash, error_dir)`: `act(group) -> Accession`
    (today's `combine_accessions`); `clean_up(group, run_uid, error=...)` moves a group
    that failed to `<error_dir>/<name>_<run_uid>/` (today's `abandon_group`), as
    `ClaimInputFiles.clean_up` absorbed `AbandonClaim`
  - `DeliverCombined(output_dir, primary_label, copy_mode)`: its check is
    `check_primary_label`; `act(accession, group, build_dir) -> Path`
  - `remove_accession_runs(group)` stays a function, as it has no configuration

  The functions they replace go (the Python API isn't under the contract), and their
  tests in `api/tests/collate/test_combine.py` call the steps.
- **A4. The combine API entry, `accessionflow/api/combine_accession_api.py`.** Done
  (2026-12-01), recorded in the entries above (Removed and Step API). The
  tests' shared helpers are in `api/tests/collate/runs.py`.
  `combine_accession_runs(runs_dir, output_dir, error_dir, quiet_period, primary_label,
  *, on_resource_clash, copy_mode, now, raise_errors) -> list[str]` moves here from
  `api/collate/composites.py`. It makes the steps and checks every one; if any group is
  quiet, it reserves the build directory and registers its clean-up on an `ExitStack`;
  then it combines, delivers and removes each group with `for_each_accession`, each
  group in its own `ExitStack` with `CombineAccessionRuns.clean_up` registered before it
  acts. It is exported from `accessionflow.api`, and the folder `collate_cli.py` calls
  it after `collate_accession_run`, as now. Its composite tests move to
  `api/tests/test_combine_accession_api.py`.
- **A5. Docs.** Done (2026-12-01), recorded in the entries above
  (Changed). It also took over Phase 10's item to document `collate folder`'s
  combiner, quiet period and directories: `docs/source/sources/folder.rst`, "Accession
  runs and combining". `docs/source/reference/api.rst` documents the two entries; the user docs
  (`docs/source/sources/folder.rst`, `docs/source/concepts.rst`) say "accession runs";
  [`CHANGELOG.md`](CHANGELOG.md) gets Step API and Removed entries; and Phase 2's export
  bullet adds `combine_accession_api` and the combine steps.

**Open questions**, each settled in the step named:

- **A3 (settled):** listing and selecting stay two steps, `ListAccessionRuns` and
  `SelectQuietGroups`: each is small and testable on its own, and a flow runs both once
  per combine run before mapping a task over the quiet groups.
- **A4 (settled):** combining doesn't become its own CLI stage now: `collate folder`
  calls `combine_accession_runs` after each run, as before, and a flow can already
  schedule the two entries separately. A separate `combine` command is a Phase 10 item,
  if the flows repository shows it's needed.

## Phase 1c: Primary accessions and the metadata store

Moved from [`ROADMAP.md`](ROADMAP.md) when Phase 1c was done (2026-12-01), as the record
of its design and its steps. The entries above record each change as it was made.

Status: **Done** (2026-12-01): P1 to P4.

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
    one removed), so a reader never sees a partial copy. Its `clean_up` removes the
    store's build directory. The skeleton copy is a model helper next to
    `Accession.unlink(keep_metadata=...)`,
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
- **P4. Docs.** Done (2026-12-01), recorded in Changed.
  `docs/source/sources/folder.rst` ("Accession runs and combining") describes the
  metadata store; `docs/source/concepts.rst` names the store's copies and links the
  `keep-metadata` skeleton to it; `docs/source/reference/api.rst` has the renamed
  entries (P1, P2) and `Accession.unlink` and `Accession.copy_metadata_skeleton`;
  Phase 2's export bullet already names the new entries and `StoreMetadataSkeleton`.
  The other entries were made with P1–P3.

Left open: whether `attach` reads the metadata store is decided when Phase 4 is
planned (see [`ROADMAP.md`](ROADMAP.md), Phase 4).

## Phase 1d: Secondary accessions

Moved from [`ROADMAP.md`](ROADMAP.md) when Phase 1d was done (2026-12-02), as the record
of its design and its steps. The entries above record each change as it was made.

Status: **Done** (2026-12-02): S1 to S6.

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
- **S6. Docs.** Done (2026-12-02), recorded in Changed. `docs/source/sources/folder.rst`
  has a "Secondary files" section (with "Moving from `attach`") and the secondary
  layout; `docs/source/stages/attach.rst` is a short deprecation page, under Reference;
  `index.rst`, `concepts.rst`, `stages/index.rst`, `stages/label.rst` and `README.md` no
  longer list `attach` as a stage; the API reference documents the two secondary
  entries; and the diagrams, regenerated by `docs/diagram-dev/generate_diagrams.py`, no
  longer have an `attach` stage. Phase 2's export bullet already named the 1d steps and
  entries.

Left open: each store receives two accessions with the same labels,
`<name>_<primary_label>` and `<name>_<secondary_label>`; whether it adds the second
one's resources to the same session is checked in Phase 9 (see
[`ROADMAP.md`](ROADMAP.md), Phase 9).
