# accessionflow workflow specification

Version 1 (draft) · 2 December 2026

Authors: Thomas G. Close, Hakim Achterberg, Aswin Narayanan, Ron Jones, James Hodson, Akshit Benniwal

## Contents

- [1. Overview](#1-overview)
- [2. Concepts](#2-concepts)
- [3. Spec layout](#3-spec-layout)
- [4. Sources](#4-sources)
- [5. Destinations, label schemes and registries](#5-destinations-label-schemes-and-registries)
- [6. Steps](#6-steps)
- [7. if and filter](#7-if-and-filter)
- [8. Combining inputs](#8-combining-inputs)
- [9. Execution](#9-execution)
- [10. Accession data structure](#10-accession-data-structure)
- [11. Worked examples](#11-worked-examples)
- [12. Open questions](#12-open-questions)
- [Appendix A. Design rationale](#appendix-a-design-rationale)

## 1. Overview

An accessionflow workflow spec is a YAML file that describes, in one place, where imaging data comes from, how it is turned into accessions, what is done to each accession, and where it is deposited. This document is a draft for the authors to refine.

Goals:

- The same spec runs end to end from `accessionflow workflow run` and deploys unchanged to a Prefect worker.
- Sources map onto Prefect triggers (schedules, events) independently of the processing steps.
- Files that arrive late (reports, sidecars) reach the right accession without re-running or waiting on the primary data.
- Conditional and datatype-specific processing is expressed in the spec, not by duplicating whole workflows.

Out of scope for now: the registry's storage backend and multi-site deployment. Appendix A records the reasoning behind each design decision.

## 2. Concepts

A workflow has two levels: sources work per trigger and produce accessions, and steps work on one accession at a time.

![Sources, steps, the registry and a destination in one example workflow](workflow-spec-overview.svg)

*Figure 1. Sources, steps, the registry and a destination in one example workflow.*

| Term | Meaning |
| --- | --- |
| Accession | The unit that flows between steps: one session, with its acquisitions and resources. Each has an identity key (e.g. `StudyInstanceUID`) that persists across runs. Section 10 details its structure. |
| Source | Where data comes from and when to look (its trigger). Its collations turn what it finds into new accessions; its attachments add late files to accessions that already exist. |
| Step | One command applied to one accession, producing one accession. Steps form a DAG through `input:`. |
| Destination | Where accessions are deposited (e.g. an XNAT server), with its connection details and the label schemes it can use. |
| Scheme | A fixed set of label levels and the rules their values must follow, e.g. `xnat`: project, subject, session. |
| Registry | A named store of the skeleton of each accession a step has emitted: identity key, labels, chosen metadata fields, primary file folders, reid mappings, deposit location. No pixel data. Attachments are matched against it. |
| Run | One execution started by one source's trigger. Each accession it produces continues as its own Prefect subflow. |

Expressions see two kinds of context:

- **Run context**: `params`, `source` (which source fired, its trigger payload) and `steps` (upstream outcomes).
- **Accession context**: `accession` (labels, metadata) and, within `filter`, each acquisition's or resource's datatype and metadata.

## 3. Spec layout

A spec has six top-level keys: `name`, `params`, `sources`, `destinations`, `registries` and `steps`. `extends:` is also supported, for sharing blocks between specs.

```yaml
name: <workflow-name>

params:                    # per-deployment values
  <param>:
    description: ...
    default: ...           # no default = required
    secret: true           # never passed through Prefect's parameter layer

sources:                   # one Prefect deployment each
  <source-name>:
    type: folder | orthanc
    trigger: ...
    ...                    # connection settings
    collate:
      <collation-name>: ...    # steps use input: <collation-name>
    attach:
      <attachment-name>: ...

destinations:
  <destination-name>:
    type: xnat | folder
    ...                    # connection details, credentials

registries:                # optional; a default under --work-dir otherwise
  <registry-name>:
    type: sqlite | postgres | folder
    ...                    # connection, encrypt_key

steps:
  - name: <step-name>
    command: <command>
    input: <collation-or-step> | [<a>, <b>, ...]
    merge: ...             # only when input is a list
    if: ...
    filter: ...
    registry: ...          # optional: which registry, retained fields, retention
    retries: 2
    retry_delay_seconds: 30
    args: { ... }
```

### 3.1 Expressions

Every substitution and condition uses `${{ ... }}`, as in GitHub Actions, e.g. `url: ${{ params.orthanc_url }}` or `if: ${{ source.name != 'reports' }}`. The expression language inside is CEL: `==`, `&&`, `||`, `!`, `in` and dotted field access, sandboxed and side-effect free. Params are read as `params.<name>`, secrets included. Param values come from `--param name=value` or a same-named environment variable, with the CLI winning.

### 3.2 Templates

Values built from metadata (collation `accession`/`acquisition` templates, label levels, a folder destination's `layout`, attachment `path:`) use Python format-string syntax, `{Field}`. The format spec after `:` is a pipe-separated chain of filters for string values, applied left to right; for other values, e.g. dates, it is an ordinary format spec.

```yaml
path: "{PatientID}/{FirstName:title}{LastName:upper}.pdf"
path: "{StudyDescription:lower|underscores}/report.pdf"    # Brain MRI -> brain_mri
accession: "{subject_uid}_{CaptureDate:%Y%m%d}"            # dates still use strftime
```

| Filter | Effect |
| --- | --- |
| `upper` | Upper case |
| `lower` | Lower case |
| `title` | Title case |
| `underscores` | Spaces replaced with underscores |

`workflow check` rejects unknown filter names. The `underscores` filter replaces today's `--spaces-to-underscores` option.

## 4. Sources

A source says where data is and when to look. Under it, named **collations** turn what it finds into new accessions, and named **attachments** add late files to accessions that already exist. Each source is one Prefect deployment, and all its collations and attachments work from the same listing on each trigger.

| Key | Meaning |
| --- | --- |
| `type` | `folder` or `orthanc`; decides which other keys are valid |
| `trigger` | `schedule: <cron>` or `event: <name>`; omitted means manual runs only |
| `settle` | Seconds a file must be unmodified before it is picked up |
| Connection | `folder`: `path`. `orthanc`: `url`, `user`, `password`, `store_dir` |
| `collate` | Named collations, each producing a stream of new accessions |
| `attach` | Named attachments, each adding files to existing accessions |

```yaml
sources:
  vectra:
    type: folder
    path: ${{ params.input_dir }}
    trigger: { schedule: "0 * * * *" }
    settle: 300
    collate:
      lesion: { ... }        # steps use input: lesion
      wholebody: { ... }     # steps use input: wholebody
    attach:
      reports: { ... }
```

- **Names.** Steps refer to collation names in `input:`, so collation and attachment names must be unique across the spec. The source's own name names the Prefect deployment and is `source.name` in expressions. A single unnamed `collate: { ... }` is shorthand for one collation named after its source.
- **Overlaps are allowed.** Each collation or attachment takes whatever its own `datatypes`, `exclude_paths` and regexes select from the listing. ACEMID's `wholebody` collation archives the same export that `lesion` collates.
- **Removing source files.** The source removes a file only after every collation or attachment that took it has finished with it.

### 4.1 Collations

Each collation takes the collate arguments: `datatypes`, `recursive`, `accession`, `accession_uid`, `acquisition`, `acquisition_id`, `resource`, `path_metadata_regex`, `metadata_tables`, `convert`, `exclude_paths`, `allow_unrecognised`, `on_resource_clash`. There is no separate `collate` step, because collation is tied to the source's type and is the point where a batch of files becomes many accessions.

```yaml
sources:
  scanner:
    type: orthanc
    url: ${{ params.orthanc_url }}
    user: ${{ params.orthanc_user }}
    password: ${{ params.orthanc_password }}
    trigger: { schedule: "*/10 * * * *" }
    settle: 300
    collate: {}      # DICOM defaults: medimage/dicom-series by StudyInstanceUID / SeriesNumber
```

### 4.2 Attachments

An attachment adds files to accessions that have already been through its `to:` step. A matched file inherits the accession's labels and deid mapping reference, then flows through every step after `to:`, and `deposit` adds it to the existing session. It matches in one of two ways:

- **`on:`** matches metadata fields read from the incoming file itself. This is the natural fit for DICOM, e.g. an SR or encapsulated PDF report sent to Orthanc days after its study.
- **`path:`** matches a template rendered from each accession's metadata. This suits files whose only identity is their name or location, e.g. `JaneSmith.pdf`.

```yaml
sources:
  pacs:
    type: orthanc
    url: ${{ params.orthanc_url }}
    trigger: { event: orthanc.stable_study }
    collate: {}
    attach:
      late-reports:
        to: label
        datatypes: [medimage/dicom-sr, application/dicom+pdf]
        on: [StudyInstanceUID]
        on_missing: defer

  dropbox:
    type: folder
    path: ${{ params.input_dir }}
    trigger: { event: accessionflow.file.created }
    attach:
      reports:
        to: label
        datatypes: [application/pdf]
        path: "{PatientID}/{FirstName}{LastName}.pdf"
        on_missing: { defer: 3d }
        on_ambiguous: quarantine
```

How matching works:

1. When the `to:` step writes an accession's skeleton to the registry, it is indexed: on the `on:` fields, or on the `path:` template rendered with the accession's metadata (`{FirstName}{LastName}.pdf` becomes `JaneSmith.pdf`).
2. When a file arrives, its own metadata or path is looked up in that index: one query per file, so cost scales with new files, not with how many accessions exist.

Details:

- **Wildcards** in `path:` (`{PatientID}/{StudyDate}/*_report.pdf`): the rendered literal part is indexed, and the wildcard is matched among the few accessions under it.
- **Casing and spaces** are handled in the template with filters, e.g. `{LastName:upper}` or `{StudyDescription:lower|underscores}` (section 3.2), so matching stays exact.
- **Fields** used by `on:` or `path:` must be kept in the `to:` step's skeleton; `workflow check` reads them off the attachment and checks.
- **Relative paths:** a `path:` template can be relative to the folders the accession's primary files came from, which the skeleton records.
- **`on_missing: defer`** keeps an unmatched file waiting. Each new skeleton is checked against waiting files, so a late match happens immediately. After the default wait of 3 days (`{defer: 7d}` to change it), a warning is raised and the file keeps waiting. The warning is a log entry plus an `accessionflow.attachment.unmatched` Prefect event, which a Prefect automation can turn into email or Slack. Other values: `skip`, `fail`, `quarantine`.
- **`on_ambiguous`** (more than one accession matched): `quarantine` (default) or `fail`.
- **Separating collations from attachments** on one source is done with datatypes: a collation that lists `medimage/dicom-series` never sees the SRs its sibling attachment takes.

## 5. Destinations, label schemes and registries

A destination is where accessions are deposited, referenced by name from `deposit`. `label` steps don't name a destination. Instead they name a **scheme**: the fixed set of label levels and the rules their values must follow. Every destination downstream of a `label` step must be able to use its scheme.

```yaml
destinations:
  myuni-xnat:
    type: xnat
    server: ${{ params.xnat_server }}
    user: ${{ params.xnat_user }}
    password: ${{ params.xnat_password }}
  hpc:
    type: folder
    path: /hpc/imaging
    layout: "{project}/{subject}/{session}"
```

| Destination type | Uses | Connection |
| --- | --- | --- |
| `xnat` | The `xnat` scheme | `server`, `user`, `password` |
| `folder` | Any scheme that provides every level its `layout` refers to | `path`, `layout` |

| Scheme | Levels | Rules |
| --- | --- | --- |
| `xnat` | `project`, `subject`, `session`, all required | XNAT ID rules: allowed characters and length |

- **Strict levels.** An unknown level key on a `label` step is rejected by `workflow check` before anything runs.
- **Early validation.** Values are checked when `label` runs, so a bad ID fails at `label` for that one accession, not at `deposit` after deidentification.
- **Compatibility.** `workflow check` confirms every destination after a `label` step can use its scheme. One labelling can feed an XNAT deposit and an HPC folder copy at the same time.
- **Room to grow.** Other schemes, e.g. `bids` for a BIDS folder layout, can be added without changing `label`.
- **Not deployment units.** Destinations have no trigger. The code's `stores/` package would follow the rename.

### 5.1 Registries

Registries hold per-accession records that later steps or runs need: the skeletons that attachments match against, the reid mappings written by `deidentify`, and join state. They are declared by name, like destinations, because much of what they hold is identifiable. A `label` skeleton kept for matching `JaneSmith.pdf` contains names and patient IDs from before deidentification, and a reid mapping is by definition the link back to them. Both belong in one encrypted, access-restricted registry, separate from records such as where a deidentified accession was deposited.

```yaml
registries:
  identifiable:                   # skeletons and reid mappings
    type: postgres
    url: ${{ params.phi_registry_url }}
    encrypt_key: ${{ params.registry_key }}
  default:                        # used by any step that names none
    type: sqlite
    path: /var/lib/accessionflow/registry.db

steps:
  - name: label
    command: label
    input: scanner
    registry:
      name: identifiable
      retain: [PatientID, FirstName, LastName]
      retention: 90d              # only as long as late attachments are plausible
    args: { ... }
  - name: deidentify
    command: deidentify
    input: label
    registry:
      name: identifiable
      retention: forever          # or the period the ethics approval requires
    args: { recipe_dir: ${{ params.recipe_dir }} }
```

| Registry key | Meaning |
| --- | --- |
| `type` | `sqlite`, `postgres` or `folder` |
| Connection | `path` (sqlite, folder) or `url` (postgres) |
| `encrypt_key` | Optional; encrypts records at rest |

| Step `registry:` key | Meaning |
| --- | --- |
| `name` | Which registry; defaults to `default` |
| `retain` | Extra metadata fields to keep. Fields needed by attachments that target this step are added automatically |
| `retention` | How long records are kept, e.g. `90d`, `2y`, or `forever` |

- `registry: <name>` is shorthand for `registry: {name: <name>}`.
- A step keeps records only if an attachment targets it (`attach.to`), a join keeps its state there, it is `deidentify`, or it has a `registry:` block.
- **Reid records.** `deidentify` writes one per accession: the original values of every metadata field it changed, and the original and pseudonymised IDs. Encryption comes from the registry's `encrypt_key`, so `deidentify` no longer takes `reid_dir` or `reid_encrypt_key`. An attachment reuses its accession's reid record, so its pseudonyms match.
- **Reading is restricted.** The workflow only writes reid records and reads the one for the accession it is handling. Bulk reads are for an authorised re-identification process, so a backend holding reid records must support separate read credentials or an audit log of reads.
- With no `registries:` block, a `default` registry under `--work-dir` is used, which suits `workflow run`. A deployed spec needs registries every Prefect worker can reach.
- Two specs that name the same registry share it, so an attachment can match accessions from another workflow.
- An attachment needs no registry reference of its own: its `to:` step names the registry.

## 6. Steps

Each entry under `steps:` runs one command on one accession at a time. `input:` names the collation or step(s) whose accessions it consumes, which fixes both data flow and execution order.

- `name:` is unique within the spec, and is what other steps and attachments (`attach.to`) reference.
- `command:` is the CLI command the step runs, one-to-one with `accessionflow <command>`.
- `args:` holds that command's arguments as YAML structure.
- `retries:` and `retry_delay_seconds:` set a per-step retry policy.
- `registry:` sets which registry the step keeps skeletons in, which fields, and for how long (section 5.1).
- `if:`, `filter:` and `merge:` are covered in sections 7 and 8.
- Order comes only from `input:`, not from position in the list, so independent branches run in parallel.

### 6.1 Commands

The usual order is label, annotate, deidentify, package, deposit. Only label and deposit are mandatory.

| Command | Main args | Notes |
| --- | --- | --- |
| `label` | `scheme`, plus that scheme's levels (`xnat`: `project`, `subject`, `session`) | The scheme fixes which level args are allowed and validates their values. Each level is set either from metadata or by `constant_labels`, never both. Writes the skeleton attachments match against. |
| `annotate` | `extract: {<field>: <specifier>}` | Fields the destination records alongside each accession, e.g. XNAT custom variables. |
| `deidentify` | `recipe_dir`, `metadata_allowlist`, `hash_uid_key` | Writes a reid record per accession to its registry. Attachments reuse their accession's record, so pseudonyms match. |
| `package` | `source_datatype`, `output_resource: {<label>: <target-spec>}` | Replaces resources with named conversions, e.g. an archive and a sample. |
| `deposit` | `destination` | Terminal. Verifies its own writes before reporting success, and records the deposit location in the registry. Appends to an existing session for attachments. |
| `gate` | none | No-op. Hang a section of the graph off it to switch the section on or off with one `if`. |

Not steps:

- **`collate`** is part of a source's collations; **`attach`**'s file matching is part of a source's attachments.
- **`check-deposit`** stays a standalone CLI audit for after-the-fact reconciliation. In a workflow, a failed verification inside `deposit` is retried like any other failure.
- **`--unlink-source`** and **`--loop`** leave the spec. The runtime owns staging directories and the registry keeps skeletons, which replaces `keep-metadata`. Source triggers replace `--loop`.

### 6.2 Gates

A `gate` passes an accession on unchanged. It exists to carry one `if:` shared by several branches, so the condition isn't repeated on each:

```yaml
  - name: research                    # the gate
    command: gate
    input: label
    if:
      condition: ${{ accession.labels.project in params.research_projects }}
      else: drop

  - name: deidentify-research         # both branches hang off the gate
    command: deidentify
    input: research
  - name: package-sample
    command: package
    input: research
```

## 7. if and filter

`if:` decides whether a step runs for an accession. `filter:` decides which acquisitions or resources within the accession it acts on. Both are blocks with their own `else:`, so the two fallbacks can never be confused.

|   | `if:` | `filter:` |
| --- | --- | --- |
| Decides | Whether the step runs for this accession | Which acquisitions/resources the step acts on |
| Can see | Run context and accession context | The same, plus each acquisition's or resource's datatype and metadata |
| `else: pass` (default) | Step skipped; the accession passes through unchanged | Unselected parts pass through unchanged |
| `else: drop` | The accession leaves this branch: no later steps run for it | Unselected parts are removed from the accession on this branch |

```yaml
- name: deidentify
  command: deidentify
  input: label
  if:
    condition: ${{ params.deidentify && accession.labels.project != 'ACEMID' }}
    else: pass
  filter:
    level: resource              # acquisition | resource
    datatype: [medimage/dicom-series]
    where: ${{ resource.metadata.Modality != 'SR' }}
    else: pass
  args: { recipe_dir: ${{ params.recipe_dir }} }
```

- A bare `if: ${{ ... }}` is shorthand for `else: pass`.
- At `level: resource`, the step sees the accession with only the selected resources. With `pass` the rest rejoin on the way out; with `drop` they are stripped from this branch.
- Routing is two steps on the same input with complementary filters or conditions and `else: drop`.
- A step skipped by `if` shows as Skipped for that accession in Prefect, which makes "why didn't this run?" answerable from the UI.
- `if.else: drop` on a `gate` step switches off everything hanging off it for that accession.

## 8. Combining inputs

When `input:` is a list, the step receives accessions from all of them. The default is a union, with no waiting; a join is opt-in.

| Mode | Waits? | Use for |
| --- | --- | --- |
| `union` (default) | No; each accession flows on as it arrives | Re-merging branches after a split; several branches into one deposit |
| `join` | Yes, until every input has produced the same accession, up to `timeout` | Two parts of one accession that come from different branches and must be deposited together |

```yaml
- name: deposit
  command: deposit
  input: [dexi, analysis]
  merge:
    mode: join
    on: session_uid        # defaults to the accession identity key
    timeout: 2h            # then warn and proceed with what arrived
  args: { destination: myuni-xnat }
```

- A join waits per accession. Its state (which inputs have arrived for each accession, and since when) is kept in a registry; the staged data itself stays in each input step's staging directory.
- An input pruned by `if.else: drop` counts as absent straight away, so the join does not wait out its timeout.
- If two union inputs share an upstream step with no complementary `filter` or `if`, `workflow check` warns that accessions may be processed twice.

## 9. Execution

The same spec runs as a complete accession flow from `accessionflow workflow run`, with no Prefect server, and deploys unchanged to a Prefect work pool. Triggers are deployment metadata, never part of the flow's logic.

|   | `workflow run` (local) | `workflow deploy` (Prefect) |
| --- | --- | --- |
| Sources | All fire once, in one invocation (`--source <name>` to limit) | One deployment per source, with its trigger |
| Triggers | Ignored | Schedule, or event trigger, on that source's deployment |
| Per accession | Processed in-process, one after another or in parallel | One subflow run each: own status, logs and retries |
| Steps run | Everything downstream of each source | Everything downstream of the firing source |
| Registries (skeletons, reid records, join state) | The default registry under `--work-dir` | Named registries every worker can reach |
| Deferred attachments | Listed as unresolved at the end | Re-checked on each run of their source; warned about after the wait period |

- **One code path.** `workflow run` calls the same Prefect flow function in-process (Prefect flows run without a server); deploy only wraps it in deployments. A local run is therefore a faithful test of the deployed one.
- **Ordering in a local run.** Within a run, collations run before attachments, and an attachment runs after its `to:` step. Reports and studies discovered together are matched in the same invocation.
- **Secrets.** `secret: true` params are resolved at deploy time into the flow, never passed through Prefect's parameter layer. Other params become Prefect deployment parameters, editable from the UI.
- **Scratch space.** `--work-dir` on `run`/`serve`/`deploy` sets the staging root, namespaced as `<work-dir>/<spec-name>/<step-name>`.
- **`workflow serve`** stays as the middle ground: local, but honouring triggers.

## 10. Accession data structure

This section describes how an accession is represented today on `main` (`accessionflow/model/`), and the changes this spec implies. An accession is the data from one experiment (an imaging session of a patient, a preclinical scan, or the imaging of a specimen or phantom), as a set of acquisitions that belong together under the same labels.

### 10.1 Object model

Three classes nest: an `Accession` holds `Acquisition`s, and each acquisition holds named `Resource`s. Each resource wraps one fileformats `FileSet`, so its datatype is a fileformats class, written in MIME-like form (e.g. `medimage/dicom-series`).

| Accession field | Type | Meaning |
| --- | --- | --- |
| `uid` | str | Identity key from collation (e.g. `StudyInstanceUID`), stable across runs |
| `labels` | dict[str, str] | Labels keyed by level, in order from the top, e.g. `{project: P1, subject: S1, session: V1}`. Empty until labelled |
| `store_type` | str or None | Destination type the labels were assigned for, e.g. `xnat`. Becomes `scheme` under this spec |
| `acquisitions` | dict[str, Acquisition] | Acquisitions keyed by ID |
| `session_resources` | dict[str, Resource] | Resources attached at accession level rather than to an acquisition |
| `run_uid` | str or None | Optional run identifier, appended to the staging directory name |
| `metadata` | Metadata | Accession-level metadata collated from its filesets, plus reserved keys (10.3) |
| `fields` | Fields | Custom fields to record at the destination (XNAT custom variables), set by `annotate` |

| Acquisition field | Type | Meaning |
| --- | --- | --- |
| `id` | str | Acquisition ID, e.g. a DICOM SeriesNumber or the value of an `acquisition` template |
| `type` | str or None | Description, e.g. SeriesDescription; None until resolved |
| `resources` | dict[str, Resource] | Resources keyed by name |
| `metadata` | Metadata | Acquisition-level metadata |

| Resource field | Type | Meaning |
| --- | --- | --- |
| `name` | str | Resource name, e.g. `DICOM`, or a `package` output label |
| `fileset` | FileSet | The files, as a fileformats object; `datatype` is its class |
| `checksums` | dict[str, str] | Per-file checksums, written to the manifest and checked on load |
| `metadata` | Metadata | Resource-level metadata read from the fileset |

### 10.2 Staging layout

Each step writes its output accessions under its own staging directory. An accession is a directory named after its labels joined by dots (plus `.<run_uid>` if set); before labelling it is named `_.<uid>`, since UIDs commonly contain dots themselves.

```yaml
<work-dir>/<spec-name>/<step-name>/
  _.<uid>/                              # collated, not yet labelled
  <project>.<subject>.<session>/        # labelled (xnat scheme)
    __METADATA__.json                   # accession metadata + reserved keys
    __FIELDS__.json                     # destination fields, from annotate
    <acq-id>.<acq-type>/                # one per acquisition ('<id>.' if type unset)
      __METADATA__.json                 # acquisition metadata
      <resource-name>/
        <files...>
        __MANIFEST__.json               # { datatype: <mime-like>, checksums: {...} }
    <session-resource-name>/            # accession-level resources
      <files...>
      __MANIFEST__.json
  __metadata__/
    <project>.<subject>.<session>.yaml  # metadata-only skeletons (today's attach input)
```

- Resources are written via a build directory and only become visible once their manifest is complete, so a reader never sees a half-written resource.
- `keep-metadata` unlinking today removes resource directories but keeps the accession and acquisition `__METADATA__.json` files, leaving a skeleton that `attach` can still load.

### 10.3 Reserved metadata keys

| Key | Level | Holds |
| --- | --- | --- |
| `__uid__` | Accession | The originating identity key, so it survives renaming to labels |
| `__labels__` | Accession | The labels in level order, so level names can be recovered on reload |
| `__store_type__` | Accession | The destination type labels were assigned for (to become `__scheme__`) |
| `__datatype__` | Fileset | The resolved fileformats type name, usable in collation templates (e.g. `{__datatype__}`) |

### 10.4 Registry skeleton (proposed)

The registry formalises today's `__metadata__` skeletons as a store that every step and worker can reach. One record is written per accession for each step that keeps skeletons (section 5.1), in the registry that step names:

| Field | Purpose |
| --- | --- |
| Identity key | `uid`, and the step that wrote the record |
| Labels and scheme | Inherited by matched attachments |
| Indexed metadata | Only the fields attachments match on (`on:` fields, `path:` template fields) |
| Rendered `path:` keys | One per attachment template, for exact-match lookup |
| Primary file folders | For `path:` templates relative to where the primary files came from |
| Reid record | Written by `deidentify`: original values of changed metadata, and original and pseudonymised IDs. Attachments reuse it so pseudonyms match |
| Deposit location | Written by `deposit`, so attachments are appended to the existing session |
| Attached files | What has already been attached, so re-checks never attach a file twice |
| Timestamps | For retention and for deferral warnings |

### 10.5 Changes implied by this spec

- `store_type` becomes `scheme`, and its reserved key `__scheme__`.
- The `__metadata__/` skeleton directory is replaced by the registry; `keep-metadata` is no longer a per-command option.
- `reid_dir` files are replaced by reid records in a registry, and `deidentify` loses `reid_dir` and `reid_encrypt_key`.
- Collation output stays as above, but is produced by a source rather than a `collate` step.
- Each accession becomes the unit of a Prefect subflow, so the staging layout above is per subflow rather than per batch.

## 11. Worked examples

### 11.1 Scheduled Orthanc pull

One collation with DICOM defaults, annotate, and retries.

```yaml
name: scheduled-scanner-drop

params:
  orthanc_url: { description: "Orthanc instance to pull DICOM sessions from" }
  orthanc_user: { description: "Orthanc username" }
  orthanc_password: { description: "Orthanc password", secret: true }
  xnat_server: { description: "XNAT server to deposit to" }
  xnat_user: { description: "XNAT username" }
  xnat_password: { description: "XNAT password", secret: true }

sources:
  scanner:
    type: orthanc
    url: ${{ params.orthanc_url }}
    user: ${{ params.orthanc_user }}
    password: ${{ params.orthanc_password }}
    trigger: { schedule: "*/10 * * * *" }
    settle: 300
    collate: {}                  # unnamed: steps use input: scanner

destinations:
  myuni-xnat:
    type: xnat
    server: ${{ params.xnat_server }}
    user: ${{ params.xnat_user }}
    password: ${{ params.xnat_password }}

steps:
  - name: label
    command: label
    input: scanner
    retries: 2
    args: { scheme: xnat, project: StudyComments, subject: PatientID, session: AccessionNumber }
  - name: annotate
    command: annotate
    input: label
    args:
      extract:
        scanner_model: ManufacturerModelName
        study_description: StudyDescription
  - name: deposit
    command: deposit
    input: annotate
    retries: 3
    retry_delay_seconds: 60
    args: { destination: myuni-xnat }
```

### 11.2 Late reports

A collation and an attachment on one folder, with deidentify shared by both.

```yaml
name: attach-sidecars
params: { ... }   # input_dir, recipe_dir, phi_registry_url, registry_key, xnat_*

sources:
  export:
    type: folder
    path: ${{ params.input_dir }}
    trigger: { schedule: "*/10 * * * *" }
    collate:
      studies: {}                # DICOM defaults
    attach:
      reports:
        to: label
        datatypes: [application/pdf]
        path: "{PatientID}/{StudyDate}/*_report.pdf"
        on_missing: { defer: 3d }
        on_ambiguous: quarantine

destinations:
  myuni-xnat:
    type: xnat
    server: ${{ params.xnat_server }}
    user: ${{ params.xnat_user }}
    password: ${{ params.xnat_password }}

registries:
  identifiable:
    type: postgres
    url: ${{ params.phi_registry_url }}
    encrypt_key: ${{ params.registry_key }}

steps:
  - name: label
    command: label
    input: studies
    args: { scheme: xnat, project: StudyComments, subject: PatientID, session: AccessionNumber }
  - name: deidentify
    command: deidentify
    input: label                 # matched reports enter here too
    registry: identifiable
    args: { recipe_dir: ${{ params.recipe_dir }} }
  - name: deposit
    command: deposit
    input: deidentify
    args: { destination: myuni-xnat }
```

### 11.3 ACEMID, one export collated two ways

Two collations on one source and a conditional deidentify. This replaces the two separate ACEMID workflows.

```yaml
name: acemid
params: { ... }   # input_dir, csv_path, recipe_dir, phi_registry_url, registry_key, xnat_*

sources:
  vectra:
    type: folder
    path: ${{ params.input_dir }}
    trigger: { schedule: "0 * * * *" }
    collate:
      lesion:
        recursive: true
        datatypes:
          - image/png
          - image/jpeg
          - medimage/vnd.canfield.whole-body-analysis-dir
          - medimage/vnd.canfield.dexi-data-dir
        exclude_paths: ["*/*/*.png", "*/*/*.jpg"]
        accession: "{subject_uid}_{CaptureDate:%Y%m%d}"
        acquisition:
          - { expr: "dermoscopy-{LesionID}", datatype: "image/png|image/jpeg" }
          - { expr: "dexi-{CaptureTime}", datatype: medimage/vnd.canfield.dexi-data-dir }
          - { expr: "analysis-{CaptureTime}", datatype: medimage/vnd.canfield.whole-body-analysis-dir }
        path_metadata_regex: [ ... ]   # as acemid-lesion.yaml
        metadata_tables:
          - { path: ${{ params.csv_path }}, rows: "fileset[image/png|image/jpeg]", joins: { ImagePath: '=HYPERLINK("{subject_uid}/{filename}")' } }
      wholebody:
        datatypes: [medimage/vnd.canfield.vectra-export, application/vnd.sqlite3]
        accession: session_uid
        path_metadata_regex: [ ... ]   # as acemid-wholebody-internal.yaml
        convert:
          - { source: medimage/vnd.canfield.vectra-export, target: medimage/vnd.canfield.vectra-export+zip }

destinations:
  myuni-xnat:
    type: xnat
    server: ${{ params.xnat_server }}
    user: ${{ params.xnat_user }}
    password: ${{ params.xnat_password }}

registries:
  identifiable:
    type: postgres
    url: ${{ params.phi_registry_url }}
    encrypt_key: ${{ params.registry_key }}

steps:
  - name: label-lesion
    command: label
    input: lesion
    args: { scheme: xnat, subject: SubjectID, session: "{SubjectID}_{CaptureDate:%Y%m%d}", constant_labels: { project: ACEMID } }
  - name: label-wholebody
    command: label
    input: wholebody
    args: { scheme: xnat, subject: SubjectID, session: session_uid, constant_labels: { project: ACEMID-Internal } }
  - name: deidentify
    command: deidentify
    input: [label-lesion, label-wholebody]   # union
    if: ${{ accession.labels.project == 'ACEMID-Internal' }}
    registry: identifiable
    args: { recipe_dir: ${{ params.recipe_dir }} }
  - name: deposit
    command: deposit
    input: deidentify
    args: { destination: myuni-xnat }
```

Both collations read the same listing, and the `wholebody` archive includes files that `lesion` also collates. The lesion accessions skip `deidentify` through `if` and pass straight to `deposit`.

## 12. Open questions

- `filter` levels: infer acquisition or resource level from what the condition refers to, instead of a `level:` key?
- Error routing: workflow-level `on_error` default with per-step override, or GitHub-style failure branches?
- Event triggers for folder sources: a bundled watcher that emits Prefect events, or polling only?
- Read restriction for registries holding reid records: separate read credentials, an audit log of reads, or both?
- Existing `reid_dir` mappings: a one-off import, or a `folder` registry type whose layout matches today's `reid_dir`?

Deferred: verify steps (headless or interactive verification of an accession).

Code renames (`store` to `deposit`, `stores/` to `destinations/`, `store_type` to `scheme`, collate and attach logic into sources) follow once the spec is accepted.

## Appendix A. Design rationale

Each entry gives the decision, why it was made, and what was considered instead.

### A.1 Sources in their own block

**Decision.** Sources are declared in a top-level `sources:` block, separate from `steps:`.

**Why.** Sources behave differently at deploy time: each maps onto a Prefect trigger and deployment, while steps map onto tasks inside a flow. Keeping them separate lets one spec hold several sources without them re-running each other's steps, and lets the runtime prune the graph to the descendants of whichever source fired.

**Alternatives considered.** Sources as ordinary first steps, as in the earlier stage list. Rejected because trigger set-up would then have to be inferred from step types.

### A.2 Collation belongs to the source

**Decision.** There is no `collate` step; collation is configured under a source.

**Why.** Collation is the boundary between two levels of work: before it there is a batch of files or studies from one trigger, after it there are many accessions, each processed on its own. It is also tied to the source's type (`collate folder` vs `collate orthanc` today) and its connection details. Every other command takes one accession and returns one accession; collation does not, which made it awkward as a step.

**Alternatives considered.** Keeping collate as a step (the first draft). Rejected once execution became per accession, because collate is the one command that turns a batch into accessions.

### A.3 Several collations per source, overlaps allowed

**Decision.** A source can have several named collations (and attachments), all working from one listing. A file may be taken by more than one of them.

**Why.** ACEMID collates one Vectra export two ways: lesion images individually, and the whole export as an archive. One source lists the folder once, owns the files, and can safely remove each file once every consumer is done with it. Overlaps are required, not an error: the archive contains the very files the lesion collation takes.

**Alternatives considered.** Two separate sources on the same path. Rejected because it polls the folder twice and neither source can safely remove files the other may still need. A one-consumer-per-file rule was also rejected, because it breaks ACEMID.

### A.4 Attachments are matched from the file, not from the accession

**Decision.** Attachments sit under sources and match each arriving file against an index of existing accessions (by `on:` metadata or by a rendered `path:` template).

**Why.** Today `attach` starts from each accession and globs for files using its metadata. Run continuously, that costs one filesystem search per remembered accession per check, needs an arbitrary age cut-off, and needs extra bookkeeping to avoid attaching a file twice. Inverted, the cost is one lookup per new file, there is no cut-off, and the source already tracks what it has handled. Rendering the `path:` template per accession and indexing the result keeps the power of today's templates: a name like `JaneSmith.pdf` cannot be parsed back into first and last name by a regex, but can be matched exactly once rendered. Placing attachments under sources gives every source type attachments for free, including Orthanc, where a DICOM SR or encapsulated PDF can arrive days after its study.

**Alternatives considered.** Keeping accession-driven attach as a step fed by a periodic registry source; a regex-only `match:` (kept as a fallback); a separate top-level `attachments:` block, which would duplicate source types, connections and triggers.

### A.5 Deferral syntax

**Decision.** `on_missing: defer` for the default wait, `on_missing: {defer: 3d}` to set it. After the wait a warning is raised and the file keeps waiting.

**Why.** The common cause of an unmatched file is late primary data, so warning while continuing to wait is the safe default. The mapping form is plain YAML that a JSON schema can validate, and it can grow (`then:`) without a syntax change.

**Alternatives considered.** `defer[3d]`, rejected as a custom mini-syntax that schema validation and editors cannot see into; a nested `then:` block by default, rejected as more than the common case needs.

### A.6 One subflow per accession

**Decision.** After collation, each accession continues as its own Prefect subflow.

**Why.** It gives per-accession status, logs and retries, stops one bad accession from failing the rest, and lets a single accession wait (for a join, a deferral or a human reviewer) without blocking others.

**Alternatives considered.** One flow run processing a whole batch, as the CLI does today.

### A.7 if and filter

**Decision.** `if:` decides whether a step runs for an accession; `filter:` selects acquisitions or resources within it. Each has its own `else: pass | drop`.

**Why.** With per-accession execution, an accession-level filter would duplicate `if`, so `filter` is limited to the levels below the accession. Both may see run context, since conditions such as `accession.labels.project in params.projects` are legitimate. Putting `else:` inside each block keeps the two fallbacks unambiguous. `if.else: drop` prunes a branch for one accession, which also lets a join stop waiting immediately.

**Alternatives considered.** A strict split where `if` sees only run context and `filter` only accession context (too restrictive); dropping `if` in favour of filter (loses the Skipped state in Prefect and evaluating before any data is touched); a top-level `else:` (ambiguous).

### A.8 Union by default, join opt-in

**Decision.** A list `input:` is a union with no waiting unless `merge: {mode: join}` is given.

**Why.** An implicit join deadlocks as soon as one branch is filtered: it would wait forever for accessions that never pass through that branch. Waiting also needs a key, a timeout and state that persists across runs, which an implicit form cannot express.

**Alternatives considered.** Implicit joins on every list input.

### A.9 Destinations and label schemes

**Decision.** Destinations are declared once in `destinations:`. `deposit` names a destination; `label` names a scheme.

**Why.** Declaring a destination once keeps its connection details in one place. A scheme gives strict, early validation: the `xnat` scheme fixes project, subject and session and XNAT's ID rules, so a bad ID fails at `label` rather than at `deposit` after deidentification. Because `label` names a scheme rather than a server, one labelling can feed several destinations, e.g. XNAT plus an HPC folder whose `layout` uses the same levels.

**Alternatives considered.** `label` naming a destination instance (ties it to one server); inferring the type from downstream deposits (ambiguous when an accession goes to an XNAT and a folder); a fully generic label hierarchy with no scheme (loses validation).

### A.10 Naming

**Decision.** `steps` (not `stages`), `input` (not `needs`), `command` (not `uses`), `deposit` (not `upload` or `store`), `destinations` (not `stores`), `scheme`, and accession / acquisition / resource throughout.

**Why.** "Stages" suggests a linear pipeline, which this is not. `input:` states data flow, not just ordering. `uses:` in GitHub Actions references a reusable action package, which our steps are not; `command:` matches the CLI one-to-one. "Destination" is the term agreed in BIFROST. Accession / acquisition / resource matches accessionflow's current code and CLI options.

### A.11 One expression syntax

**Decision.** All substitutions and conditions use `${{ ... }}`, including params, evaluated with CEL.

**Why.** It is familiar from GitHub Actions, shows clearly where an expression starts and ends, and replaces two syntaxes (`${param}` and expressions) with one. CEL's operators match GitHub's closely, it is sandboxed, and it has a maintained Python implementation.

**Alternatives considered.** Keeping `${param}` alongside expressions; Jinja expressions; a custom grammar.

### A.12 Verification belongs inside deposit

**Decision.** `deposit` verifies its own writes; `check-deposit` is not a workflow step.

**Why.** A deposit that needs a separate step to discover whether it worked has the order wrong. Verifying inside `deposit` lets ordinary retries handle failures and means the registry only records confirmed deposits. `check-deposit` stays useful as an out-of-band audit.

**Alternatives considered.** A `check-deposit` step after every deposit.

### A.13 Gates

**Decision.** A no-op `gate` command carries one `if:` shared by several branches.

**Why.** It avoids repeating the same condition on sibling steps, where copies drift apart, and shows a switched-off section as one Skipped step. It adds no new capability and could be dropped if specs never repeat conditions.

**Alternatives considered.** Repeating the `if:` on each branch.

### A.14 The registry

**Decision.** Skeletons kept by `--unlink-source keep-metadata` become a registry with defined contents and an index.

**Why.** Attachments, joins and deferrals all need durable, queryable state that outlives a step's staging directory and is reachable from every worker. Formalising it states what the skeleton is for and which fields it must keep.

**Alternatives considered.** Continuing to scan `__metadata__/` directories, which does not scale and is not shared between workers.

### A.15 Named registries

**Decision.** Registries are declared by name in `registries:`, and each step's optional `registry:` block says which one it uses, what it keeps and for how long.

**Why.** Skeletons kept for matching are often identifiable: a `label` skeleton holds names and patient IDs from before deidentification, while a `deposit` record holds only pseudonymised IDs and a location. Naming registries lets the identifiable records live beside the reid mappings, encrypted and access-restricted, with short retention, while other records live elsewhere for longer. It also lets two specs share a registry so attachments can match across workflows. Where the store lives is shared by all workers, so it is declared once; what each step keeps is a per-step choice.

**Alternatives considered.** A single registry for the whole workflow (mixes identifiable and non-identifiable records); a per-step backend definition (repeats connection details and stops specs sharing a registry).

### A.16 Reid mappings in registries

**Decision.** `deidentify` writes its reid mappings to a registry instead of to files under `reid_dir`.

**Why.** A reid mapping is the same kind of record as a skeleton: per accession, keyed by its identity, identifiable, written by one step and read later. Keeping both in one registry puts all identifiable data under one encryption key, one access policy and one backup regime, makes mappings available to every Prefect worker without a shared filesystem, and lets attachments reuse their accession's pseudonyms by a direct lookup. Long retention for reid records and short retention for matching skeletons are both per-step settings.

**Alternatives considered.** Keeping `reid_dir` and `reid_encrypt_key` as `deidentify` arguments alongside a separate registry.
