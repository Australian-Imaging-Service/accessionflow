.. _source-folder:

Folders
=======

``collate folder`` reads files from directories on a local path or a mounted file
system, reads each file's metadata (DICOM tags by default), and collates the files into
accessions, acquisitions and resources. It labels each accession with a project,
subject and session from its metadata (``--project``, ``--subject`` and ``--session``,
named and defaulted as in ``label xnat``, with ``--scan`` and
``--constant-project-id``), whatever store it is going to, and writes it to
``OUTPUT_DIR`` as ``<name>_combined`` once it has had no new data for
``--wait-period`` seconds (see :ref:`source-folder-accession-runs`), where ``<name>`` is
a hash of its project, subject and session (see :ref:`concepts-staging` for the layout,
and
:ref:`concepts-finding-by-labels`). It doesn't need the ``label`` stage.

.. code-block:: console

    $ accessionflow collate folder /data/incoming/*.dcm /data/staging/collated

* ``INPUT_PATHS`` — one or more directories, or glob patterns that select the files
  directly (``ACFLOW_INPUT_PATHS``)
* ``OUTPUT_DIR`` — where the collated accessions are written (``ACFLOW_OUTPUT_DIR``)

The input files are always consumed: each one is moved out of ``INPUT_PATHS`` when it
is collated. ``--unlink-source`` is deprecated and has no effect.


.. _source-folder-accession-runs:

Accession runs and combining
----------------------------

Collating is done in two parts, so that the data of a session that arrives over a while
(e.g. a scanner sending its series one by one) still ends up in one accession:

1. **A run.** Each run of ``collate folder`` (once, or every ``--loop`` seconds) lists
   the files in ``INPUT_PATHS`` and claims them, moving them into its own directory in
   ``--working-dir`` (by default ``OUTPUT_DIR/__processing__``), so files that arrive
   while it runs are left for the next run. It collates the claimed files into
   accessions and delivers each one to the accession-runs directory, ``--runs-dir`` (by
   default ``OUTPUT_DIR/__runs__``), as an *accession run* named
   ``<name>_<run-uid>``. The run UID is the time of the run and six random hex
   characters, e.g. ``20261125073856_a3f09c``.
2. **Combining.** After each run, the accession runs of each session that has had no
   new accession run for ``--wait-period`` seconds (its quiet period; 0, the default,
   combines them at once) are combined into one accession in ``OUTPUT_DIR``, named
   ``<name>_<primary-label>`` (``--primary-label``, ``combined`` by default). A
   metadata-only copy of each is kept in the metadata store, ``--metadata-store`` (by
   default ``OUTPUT_DIR/__metadata_store__``), as ``<name>``, and the accession runs are
   removed. Only the combined accessions are seen by the later stages and the stores.

**The metadata store** holds the *skeleton* of each accession delivered to
``OUTPUT_DIR``: its own ``__METADATA__.json`` (and ``__FIELDS__.json``) and each
acquisition's ``__METADATA__.json``, but none of its data, the same skeleton that
``--unlink-source keep-metadata`` leaves (see :ref:`concepts-unlink-source`). A copy is
named by the hash of the labels alone, so it can be found by its labels like any staged
accession (see :ref:`concepts-finding-by-labels`), and a later combine of the same
session replaces it. A copy is built in the store's own ``__build__`` directory and
renamed into place, so it is never seen half-written. The copies stay after the later
stages have consumed the delivered accessions, so that secondary files that can't be
labelled on their own (e.g. raw PET list-mode files) can be matched to their session
later (see :ref:`source-folder-secondary`). A copy is removed once its session's
secondary accession has been combined.

What can't be delivered is kept, never deleted:

* files that no ``--datatype`` recognised (and ``--allow-unrecognised`` let through),
  files of an ``--ignore-datatype``, and the files of an accession that failed, e.g.
  one that couldn't be labelled, are moved to ``--unprocessed-dir`` (by default
  ``OUTPUT_DIR/__unprocessed__``), in a directory per run with an ``unprocessed.json``
  saying why each file was left
* the files of a run that failed as a whole, and the accession runs of a session that
  couldn't be combined, e.g. because two of them disagree, are moved to ``--error-dir``
  (by default ``OUTPUT_DIR/__error__``), with an ``error.json`` recording the error. So
  are the accession runs of a session whose metadata couldn't be stored, though its
  combined accession stays delivered

.. code-block:: text

    OUTPUT_DIR/
        6ccca774af6dd3be_combined/            # a combined accession, for the later stages
        6ccca774af6dd3be_secondary/           # its combined secondary accession
        __runs__/                             # accession runs, waiting to be combined
            3f9a0c1d2e4b5a67_20261125073856_a3f09c/
        __secondary_runs__/                   # secondary accession runs, likewise
        __metadata_store__/                   # metadata-only copies of the accessions
            6ccca774af6dd3be/
        __processing__/                       # a run's claimed files, while it runs
        __unprocessed__/<run-uid>/            # files a run couldn't deliver
        __error__/                            # failed runs and groups of accession runs
        __build__/                            # accessions being built

The directories whose names start with ``__`` are skipped by the later stages. From
Python, the two parts are
``accessionflow.sources.folder.api.collate_primary_accession_run`` and
``accessionflow.api.combine_primary_accession_runs``, and for secondary files
``accessionflow.sources.folder.api.collate_secondary_accession_run`` and
``accessionflow.api.combine_secondary_accession_runs`` (see :doc:`/reference/api`).


.. _source-folder-secondary:

Secondary files
---------------

Some of the files an imaging device produces don't carry the metadata to work out their
project, subject and session, e.g. the raw list-mode and count-rate files a Siemens PET
scanner exports beside its DICOM images. ``collate folder`` collates these *secondary*
files too, by matching each one to an accession it has already combined from the
*primary* files, through the copy of that accession's metadata in the metadata store,
and taking its labels and metadata from there. Each loop, after the primary files are
collated and combined:

1. **A secondary run.** The files in ``--secondary-input`` (a directory or glob
   pattern, as ``INPUT_PATHS``, which can be repeated) are matched to the copies in the
   metadata store. For each copy, ``--secondary-glob`` is filled in from the copy's
   metadata (its ``{field}`` placeholders) and selects its files: a relative pattern is
   resolved against each ``--secondary-input`` directory, an absolute one against the
   files' paths. A file no copy selects yet, e.g. because its primary files haven't
   been combined, stays where it is for a later run. The selected files are claimed,
   and ``--secondary-id-pattern``, a regular expression matched against each one's
   path, gives the acquisition it belongs to (its named group ``id``, and optionally
   ``type``) and its resource (``resource``). A file whose acquisition is one of the
   copy's joins an acquisition of that ID, type and metadata; any other gets a new
   acquisition, typed by ``type``, or its ID. Each copy's files are delivered as a
   *secondary accession run*, ``<name>_<run-uid>``, to ``--secondary-runs-dir`` (by
   default ``OUTPUT_DIR/__secondary_runs__``).
2. **Combining.** The secondary accession runs of each session that has had no new one
   for ``--wait-period`` seconds are combined into one accession in ``OUTPUT_DIR``,
   ``<name>_<secondary-label>`` (``--secondary-label``, ``secondary`` by default),
   beside the session's ``<name>_<primary-label>``, and the session's copy is removed
   from the metadata store, as it is no longer needed. Secondary files of the session
   that arrive later match no copy, so they stay in the input.

A file that is selected but can't be delivered is moved to ``--unprocessed-dir``, with
the reason ``unmatched`` and a ``detail`` in ``unprocessed.json``: one that more than
one copy selects, one whose path ``--secondary-id-pattern`` doesn't match, one that
isn't a ``--secondary-datatype``, or one whose ``type`` differs from the copy's
acquisition of the same ID. The secondary part shares ``--working-dir``,
``--unprocessed-dir``, ``--error-dir``, ``--metadata-store``, ``--wait-period``,
``--copy-mode`` and ``--on-resource-clash`` with the primary part.

For example, to collate DICOM from ``/data/incoming/dicom`` and the raw PET files from
``/data/incoming/raw``, each in a directory named after its patient ID::

    accessionflow collate folder /data/incoming/dicom /data/staging \
        --wait-period 600 \
        --secondary-input /data/incoming/raw \
        --secondary-datatype "medimage/vnd.siemens.syngo-mi.vr20b.raw-data" \
        --secondary-glob "{PatientID}/*.ptd" \
        --secondary-id-pattern '.*/[^.]+\.[^.]+\.[^.]+\.(?P<id>\d+)\.[A-Z]+_(?P<resource>[^.]+).*'

Some limits:

* ``--secondary-input`` must be in folders separate from ``INPUT_PATHS``; an overlap is
  refused before anything is collated.
* The placeholders are filled in from the copy's saved metadata, so they can't use the
  attributes of a DICOM value, e.g. ``{PatientName.family_name}``; use the whole field,
  e.g. ``{PatientName}``, with ``--secondary-spaces-to-underscores`` if the file names
  have underscores for spaces.
* ``--secondary-label`` can't be the same as ``--primary-label``.

.. _source-folder-from-attach:

Moving from ``attach``
^^^^^^^^^^^^^^^^^^^^^^

The ``attach`` command, which matched secondary files to the staged accessions in a
directory, is deprecated (see :doc:`/stages/attach`). Its arguments move onto the
options of ``collate folder``:

=========================================  ============================================
``attach``                                 ``collate folder``
=========================================  ============================================
the directory ``GLOB`` searched            ``--secondary-input``
``DATATYPE``                               ``--secondary-datatype``
``GLOB``                                   ``--secondary-glob``, relative to
                                           ``--secondary-input``
``ID_PATTERN``                             ``--secondary-id-pattern``
``--spaces-to-underscores``                ``--secondary-spaces-to-underscores``
``INPUT_DIR``, ``OUTPUT_DIR``              none: the files are matched to the
                                           accessions ``collate folder`` combines, and
                                           delivered beside them
``--unlink-source``                        none: the files are always moved
=========================================  ============================================


.. _source-folder-grouping:

Grouping files into accessions, acquisitions and resources
----------------------------------------------------------

Three options decide which accession, acquisition and resource each file belongs to,
each taking a :ref:`specifier <concepts-specifiers>` and the datatype it applies to:

* ``--accession`` — files with the same value are collated into the same
  accession, and the value is its UID. Defaults to ``StudyInstanceUID`` for DICOM. This
  isn't DICOM's ``AccessionNumber``, which is just another field that can be used here
  or to label the accession
* ``--acquisition`` — files with the same value are collated into the same
  acquisition, and the value is its ID. Defaults to ``SeriesNumber`` for DICOM. If no
  ``--acquisition`` spec matches a fileset, its
  acquisition is named after its resource
* ``--resource`` — names the resource. If no ``--resource`` spec matches a fileset, its
  resource is named after its type, e.g. ``dicom-series`` or ``vectra-export``

There are no defaults for formats other than DICOM. Each option can be repeated to treat
datatypes differently.

Non-DICOM data (raw exports, image files, vendor directory formats) needs ``--datatype``
set to the relevant `FileFormats <https://arcanaframework.github.io/fileformats/>`_
MIME-like type(s), and usually its own ``--accession``/``--acquisition``/``--resource`` specs,
since the DICOM defaults won't apply. Any format that FileFormats can read metadata from
can be collated (see :doc:`/developer/file_formats`).


.. _source-folder-path-metadata:

Pulling extra metadata from file and directory paths
----------------------------------------------------

Not everything you need is necessarily readable from a file's own headers: a raw format
might carry no metadata at all, or your incoming data might already be organised into
directories that encode something useful (a cohort label, a scanner ID, ...) that never
made it into the DICOM tags. ``--path-metadata-regex`` pulls extra metadata fields out
of a resource's own file or directory path instead, through the named groups of a Python
regular expression. It is often the easiest way to get a field that the data store needs
(e.g. a project ID) when the instrument itself doesn't write it anywhere in the file:

.. code-block:: console

    $ accessionflow collate folder /data/incoming/cohort-A /data/staging/collated \
        --path-metadata-regex '.*/(?P<cohort>[^/]+)$' medimage/dicom-series

Here, anything found under a ``.../cohort-A/...`` directory gets a ``cohort`` metadata
field set to ``cohort-A``, alongside whatever is read from its DICOM headers. It can be
used anywhere a metadata field can, e.g. in a ``--project`` specifier when labelling.

* The regex is matched (with ``re.match``, so from the start of the string, but not
  necessarily the whole of it unless you anchor it with ``$`` as above) against the
  resource's own directory, or its file path for single-file formats, not against the
  whole ``INPUT_PATHS`` argument.
* The second argument restricts which datatype the pattern applies to. It is matched
  with ``isinstance``, so a broader datatype like ``medimage/dicom-collection`` also
  matches ``medimage/dicom-series``.
* It can be repeated for different datatypes and patterns.
* If a resource matches the datatype but its path doesn't match the regex, that's a
  hard error: it aborts the whole run rather than skipping that one accession, so keep
  the pattern narrow enough that it only applies to data you know follows the
  convention.

If you don't need the full power of a regular expression, ``--path-metadata`` takes a
simpler, glob-like pattern instead, with a ``{name}`` placeholder for each part of the
path to extract into the metadata field ``name``. The example above becomes:

.. code-block:: console

    $ accessionflow collate folder /data/incoming/cohort-A /data/staging/collated \
        --path-metadata '{cohort}' medimage/dicom-series

* ``{name}`` matches all or part of a single path segment (it doesn't match ``/``).
  ``name`` must be a valid Python identifier, and a name repeated in the pattern must
  have the same value each time.
* ``*`` matches anything within a segment, ``**`` anything across segments (``**/``
  zero or more whole segments), ``?`` a single character and ``[...]``/``[!...]`` a
  (negated) set of characters, as in a shell glob. ``{{`` and ``}}`` match literal
  braces, and every other character matches itself.
* Unless it starts with ``/``, a pattern only needs to match the trailing segments of
  the path, so ``{cohort}`` matches the last segment of ``/data/incoming/cohort-A``.
  It always has to match up to the end of the path.

Each pattern is translated into the equivalent regular expression, so the same rules
about the datatype, repeating the option and a path that doesn't match apply. For
example, ``{subject}_{session}/resource/*.dcm`` becomes::

    (?:.*/)?(?P<subject>[^/]+)_(?P<session>[^/]+)/resource/[^/]*\.dcm$

The two options can be used together: the ``--path-metadata`` patterns are applied
first, so a ``--path-metadata-regex`` wins where both set the same field.

What the pattern is matched against
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The pattern (or regex) is matched against the path of the resource, not of each of its
files. A single-file datatype like ``medimage/dicom-image`` or ``generic/file`` is
matched by the file's own path, but a multi-file one like ``medimage/dicom-series`` is
matched by the directory that holds its files. So for files in
``/data/sub01_ses02/resource/``:

.. code-block:: console

    # a DICOM series is matched by its directory, so the pattern ends there
    --path-metadata '{subject}_{session}/resource' medimage/dicom-series

    # a single file is matched by its own path, so the pattern includes the file name
    --path-metadata '{subject}_{session}/resource/*.dcm' medimage/dicom-image

Both set ``subject`` to ``sub01`` and ``session`` to ``ses02``. A pattern ending in
``*.dcm`` used with ``medimage/dicom-series`` never matches, so the run fails.

Placeholders sharing a segment
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Where two placeholders share a segment, the first takes as much of it as it can, so
``{subject}_{session}`` splits a directory named ``sub01_ses_02`` into ``subject``
``sub01_ses`` and ``session`` ``02``. That's fine as long as the values themselves
never contain ``_``. If they can, use ``--path-metadata-regex`` with a group that
excludes it instead, e.g. to stop ``subject`` at the first ``_``:

.. code-block:: console

    --path-metadata-regex '.*/(?P<subject>[^_/]+)_(?P<session>[^/]+)/resource$' \
        medimage/dicom-series


Skipping the file headers
^^^^^^^^^^^^^^^^^^^^^^^^^

When every field you need comes from the path (or a metadata table), reading each
file's header is wasted work, which can add up over many files on a network file
system. ``--dont-read-metadata <datatype>`` stops the files of that datatype being read
for metadata, so the only fields they have are the ones set from the path or a table:

.. code-block:: console

    $ accessionflow collate folder /data/incoming /data/staging/collated --recursive \
        --datatype medimage/nifti-gz \
        --path-metadata '{subject}/{subject}_*.nii.gz' medimage/nifti-gz \
        --accession subject all \
        --dont-read-metadata medimage/nifti-gz

The datatype is matched with ``isinstance``, like ``--path-metadata``'s, and the option
can be repeated. A field that would only have come from the header, e.g. one used in a
later ``--project`` specifier or by ``store xnat --date``, is then missing.


.. _source-folder-metadata-tables:

Joining metadata from a table
-----------------------------

``--metadata-table <path> <row-frequency> <join-exprs>`` merges the columns of a CSV or
TSV table into the metadata, e.g. a spreadsheet exported alongside the images:

* ``<path>`` — the table. Its format is detected from its extension; a different format
  can be forced by appending its MIME type in square brackets, e.g.
  ``path/to/table.dat[text/csv]``
* ``<row-frequency>`` — what each row describes: ``accession``, ``acquisition``, ``resource``,
  ``fileset``, or ``fileset[<mime-type>]`` to join only files of those types (several can
  be ``|``-separated, e.g. ``fileset[image/png|image/jpeg]``)
* ``<join-exprs>`` — a comma-separated list of ``<column-name>=<cell-value>``
  expressions, all of which must hold for a row to match. A ``<cell-value>`` is a
  metadata field, or a format string over several, e.g. ``{PatientID}_{SessionID}``

All the columns of the matching row are merged into the target's metadata. This
example extracts the relative path of each image with ``--path-metadata-regex`` and
uses it to join a table whose ``ImagePath`` column holds spreadsheet ``HYPERLINK()``
formulas:

.. code-block:: console

    $ accessionflow collate folder ... \
        --path-metadata-regex '.*/(?P<relpath>[\w-]+/[\w-]+\.(?:png|jpg))' 'image/png|image/jpeg' \
        --metadata-table path/to/table.csv[text/csv] 'fileset[image/png|image/jpeg]' \
            'ImagePath=HYPERLINK("{relpath}")'


.. _source-folder-recursive:

Recursing into nested directory formats
---------------------------------------

``--recursive`` descends into the input directories. For plain file datatypes it just
flattens the tree. When a ``--datatype`` (or ``--ignore-datatype``) is a *directory*
format, the walk instead stops descending into a directory as soon as it validates as
one of them: a ``--datatype`` match is taken whole (its contents are never looked at
individually), an ``--ignore-datatype`` match is skipped whole, and anything else is
descended. This is how you pull a nested directory format out of a larger vendor
export:

.. code-block:: console

    $ accessionflow collate folder /data/incoming /data/staging/collated --recursive \
        --datatype medimage/vnd.canfield.whole-body-analysis-dir \
        --datatype medimage/vnd.canfield.dexi-data-dir \
        --exclude-path '*/*/*.png'

``generic/directory`` and ``generic/file-set`` can't be used as a ``--datatype`` with
``--recursive``, since they match every directory, at every depth.


.. _source-folder-skip:

Deciding what to skip
---------------------

Anything found under the input paths that no ``--datatype`` recognises is a hard error
by default. Three options relax that, from most to least targeted:

* ``--exclude-path <glob>`` drops a path *before* it is classified, matching the path
  **relative to its input directory**. So it removes a path even if a ``--datatype``
  would have claimed it, e.g. a vendor thumbnail that happens to be a valid
  ``image/png`` three directories deep, while keeping your real ``image/png`` two deep.
  ``*`` does not cross ``/``, ``**`` does. Repeatable.
* ``--ignore-datatype <mime>`` names a datatype that *is* recognised but isn't wanted:
  its filesets are dropped from the result, and (with ``--recursive``) matching
  directories are skipped without descending. Repeatable.
* ``--allow-unrecognised <regex>`` matches the **basename** of any leftover path that no
  datatype recognised, and skips it instead of raising. ``--allow-unrecognised '.*'``
  tolerates every stray file. It never affects a recognised fileset.

A path that matches none of these, nor a ``--datatype``, still aborts the run.


.. _source-folder-clashes:

Handling resource-name clashes
------------------------------

If two filesets resolve to the same acquisition and resource name, the run aborts unless
you say what to do about it. ``--on-resource-clash`` takes ``<policy> <scope>`` and is
repeatable; a clash is resolved by the first entry whose ``<scope>`` (a MIME-like, a
``|``-union, or ``all``) covers **both** filesets:

* ``merge`` folds them into a single ``SetOf[...]`` resource, e.g. the PNG and JPEG
  views of one lesion, with ``--on-resource-clash merge 'image/png|image/jpeg'``
* ``avoid`` appends a ``__2``/``__3`` suffix
* ``overwrite`` replaces the existing resource

A clash that no entry's scope covers (e.g. a PNG colliding with a directory format)
always raises. Tighten ``--acquisition``/``--resource`` so the two don't collide, or add a scope
that deliberately covers both.


.. _source-folder-layout:

Laying out the files of a resource
----------------------------------

``--collate-resources <mime-type> <collation>`` flattens the files of a datatype into
their resource directory as they are collated, regardless of how they were laid out at
the source. ``<collation>`` is one of ``any``, ``siblings`` or ``adjacent`` (the default
is ``siblings``).


Series without numbers
----------------------

The default ``--acquisition`` spec, ``SeriesNumber``, must resolve for every DICOM series. For
sources that don't number their series, give an explicit
``--acquisition SeriesInstanceUID medimage/dicom-collection`` instead. (``collate orthanc``
falls back to the ``SeriesInstanceUID`` automatically, see :ref:`source-orthanc-fallbacks`.)
