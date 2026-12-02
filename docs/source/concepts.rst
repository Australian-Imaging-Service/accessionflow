.. _concepts:

Concepts
========

This page covers the ideas that every stage relies on. The pages for the
:ref:`sources <sources>`, :ref:`stages <stages>` and :ref:`data stores <stores>` link
back here rather than repeating them.


.. _concepts-accession-flows:

Accession flows
---------------

An *accession flow* is the chain of stages that takes accessions from where their files
come from to the data store they are deposited in. Each stage is a separate command that
reads the previous stage's output directory and writes its own:

.. code-block:: text

    collate <source>  →  label <store>  →  [deidentify]  →  [package]
                      →  store <store>  →  check-store <store>

* :ref:`Sources <sources>` are where files come from. Each one provides a ``collate``
  subcommand, e.g. ``collate folder`` or ``collate orthanc``.
* :ref:`Data stores <stores>` are where accessions are deposited. Each one provides
  ``label``, ``store`` and ``check-store`` subcommands, e.g. ``label xnat``.
* The :ref:`stages <stages>` in between (``deidentify``, ``package`` and ``annotate``)
  work the same way whatever the source and store, and are all optional. Secondary
  files, which can't be labelled on their own, are collated with the primary files
  (see :ref:`source-folder-secondary`).

Because the stages only communicate through directories, they can be run one after
another by hand, on separate schedules, on separate machines sharing a file system, or
continuously as services (see :ref:`concepts-looping`).


.. _concepts-model:

Accessions, acquisitions and resources
--------------------------------------

The data is modelled so that it isn't specific to imaging or to one data store:

Accession
    The data from one experiment, handed from stage to stage, e.g. an imaging session
    of a patient, a preclinical scan of an animal, the imaging of a tissue specimen or
    phantom, or a sequencing run. Its labels, which say where it belongs in the data
    store, are set by the ``label`` stage. An accession is not a RIS accession number:
    DICOM's ``AccessionNumber`` is just one metadata field that can be used to label
    it.
Acquisition
    One distinct dataset within an accession, e.g. a scan or a sequencing library. For
    DICOM it is one series, not DICOM's narrower sense of an acquisition within a
    series.
Resource
    A set of files holding one form of an acquisition's data, e.g. its DICOM or NIfTI
    version, or of the accession itself for accession-level resources.

Each data store has its own names for these:

.. list-table::
    :header-rows: 1

    * - AccessionFlow
      - XNAT
      - Folder store
    * - accession
      - session, a kind of XNAT experiment (within a project and subject)
      - the session folder, ``<project>/<subject>/<session>``
    * - acquisition
      - scan
      - ``<id>.<description>`` folder
    * - resource
      - resource
      - resource folder


.. figure:: /_static/images/diagrams/accessionflow-model.svg
   :alt: An accession containing acquisitions, each containing resources, and what XNAT and a folder store call each level
   :width: 100%
   :align: center
   :figclass: only-light

.. figure:: /_static/images/diagrams/accessionflow-model-dark.svg
   :alt: An accession containing acquisitions, each containing resources, and what XNAT and a folder store call each level
   :width: 100%
   :align: center
   :figclass: only-dark


.. _concepts-staging:

Staging directories
-------------------

Each stage writes its accessions to its output directory in a plain, human-readable
layout:

.. code-block:: text

    <accession>/
        __METADATA__.json                  # accession-level metadata
        <acquisition-id>.<description>/
            __METADATA__.json              # acquisition-level metadata
            <resource>/
                __METADATA__.json          # resource-level metadata
                __MANIFEST__.json          # checksums + datatype
                <data files>

An accession that hasn't been labelled yet is named ``_.`` followed by its UID (e.g. the
DICOM ``StudyInstanceUID``), and its acquisitions have no description yet. Once
labelled (see :ref:`concepts-labels`), it is named by a hash of its labels, followed by
a suffix: ``<name>_combined`` for an accession that ``collate folder`` has combined (its
primary label, ``--primary-label``), ``<name>_<run-uid>`` for one collate run's
accession in the accession-runs directory (see :ref:`source-folder-accession-runs`), or
``<name>`` alone from ``label xnat``, as for an accession's metadata-only copy in the
metadata store of ``collate folder`` (see :ref:`source-folder-accession-runs`).
``<name>`` is the first 16 hex characters of the SHA-256 of
``<project>.<subject>.<session>``, e.g. ``6ccca774af6dd3be``. The labels themselves are
saved only in the accession's ``__METADATA__.json``, under ``__labels__``. So the name
holds no personal health information, such as a patient ID in the subject, while the
accessions of one session still share it. ``annotate`` adds a ``__FIELDS__.json``
alongside the accession's metadata (see :doc:`stages/annotate`).

Accessions are built in a ``__build__`` subdirectory of the output directory and moved
into place once they are complete, so a later stage never sees a partly written one.
The manifests let the stages check that files haven't changed since an earlier stage
wrote them.

.. figure:: /_static/images/diagrams/accessionflow-staging.svg
   :alt: Accessions moving from a source through the collated, labelled, annotated and deidentified staging directories to a data store
   :width: 100%
   :align: center
   :figclass: only-light

.. figure:: /_static/images/diagrams/accessionflow-staging-dark.svg
   :alt: Accessions moving from a source through the collated, labelled, annotated and deidentified staging directories to a data store
   :width: 100%
   :align: center
   :figclass: only-dark

See :doc:`developer/data_model` for working with this layout from your own scripts.


.. _concepts-finding-by-labels:

Finding an accession by its labels
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Since a staged accession's name is a hash, look it up by the labels saved in its
metadata, e.g. with ``grep`` or ``jq``:

.. code-block:: console

    $ grep -l '"subject": "Session_Label"' /data/staging/*/__METADATA__.json
    /data/staging/6ccca774af6dd3be_combined/__METADATA__.json

    $ jq -c .__labels__ /data/staging/*/__METADATA__.json
    {"project":"QUICKSTART","subject":"Session_Label","session":"1_2_826_..."}

or work the name out from the labels, as escaped by labelling, with Python:

.. code-block:: console

    $ python3 -c "
    from accessionflow.helpers.run_uid import staged_name
    print(staged_name({'project': 'QUICKSTART', 'subject': 'Session_Label', 'session': '...'}))
    "

The hash has no key: it keeps the labels out of plain sight, in directory listings and
logs, but doesn't anonymise them. A subject or session that can be guessed, e.g. a short
patient ID, can be recovered by hashing candidates.


.. _concepts-specifiers:

Metadata fields and specifiers
------------------------------

The options that decide how files are collated (``--accession``, ``--acquisition``,
``--resource``) and labelled (e.g. ``--project``) take a *specifier*: the
name of a metadata field to take the value from. For DICOM the fields are the DICOM
keywords, e.g. ``StudyInstanceUID`` or ``SeriesDescription``, and a specifier can index
a multi-valued one, e.g. ``ImageType[2:]``. Other formats provide their own fields, and
:doc:`sources/folder` can add more from the files' paths or from a table.

A specifier can instead be a Python format string over several fields, to compose a
value from more than one and/or apply formatting:

.. code-block:: console

    $ accessionflow collate folder ... --accession '{PatientID}_{StudyDate:%Y%m%d}' all

A specifier is treated as a format string if it contains a ``{``, and as a plain field
name otherwise. A ``%``-style format spec on a field (``{StudyDate:%Y%m%d}``) works
whether that field is still a date value or has become a plain string (e.g. after being
reloaded from a ``__METADATA__.json`` file written by an earlier stage): a plain string
is parsed as a date first if the format spec looks like it wants one. If a field in the
specifier can't be resolved at all, that part of the value falls back to a placeholder
(see :ref:`concepts-invalid`).

The options of ``collate folder`` take a specifier and the datatype it applies to,
e.g. ``--acquisition SeriesNumber medimage/dicom-collection``, and can be repeated to treat
datatypes differently. ``all`` applies a specifier to every datatype, as above.


.. _concepts-labels:

Labels and data stores
----------------------

Every accession is labelled with a project, a subject and a session, whatever data store
it is going to, each taken from its metadata (``--project``, ``--subject`` and
``--session``, see :ref:`concepts-specifiers`). ``collate folder`` labels the accessions
as it collates them; the accessions of other sources, e.g. ``collate orthanc``, are
labelled by the :doc:`label stage <stages/label>`, ``label xnat``.

Each store names an accession from these labels when it stores it: XNAT uses them as
its project, subject and session IDs, and the folder store deposits the accession under
``<root>/<project>/<subject>/<session>/``. Nothing about a store is recorded with the
accession, so a labelled accession can go to any store. A store refuses one whose labels
it can't use, e.g. the folder store a label that isn't a valid folder name.

The deprecated ``label folder --level`` names its own levels: it labels the accession
with a project, subject and session made from them, and keeps the levels in the
accession's metadata, where ``store folder`` builds its folders from them (see
:doc:`stores/folder`).

The project is also what :doc:`stages/deidentify` uses to choose a recipe.

.. _concepts-invalid:

When a label can't be resolved
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

If a field a label is taken from isn't present in an accession's metadata, the
accession isn't dropped. It is given a unique placeholder label instead
(``INVALID_MISSING_<FIELD>_<random>``) and saved under an ``__invalid__`` subdirectory of
the output directory, e.g. ``labelled/__invalid__/<name>/``, with the placeholder in its
saved ``__labels__`` (see :ref:`concepts-finding-by-labels`), rather than alongside the
accessions that were labelled normally. A misconfigured field, or an
accession that genuinely doesn't have the data it needs, can then be found and reviewed
or reprocessed, rather than only showing up as a line in the logs.


.. _concepts-unlink-source:

Cleaning up previous stages
---------------------------

By default every stage leaves its input in place. ``--unlink-source`` removes the input
once it has been processed successfully. What it removes depends on whether the input is
a directory that *AccessionFlow* wrote:

``collate folder``
    The input files live somewhere *AccessionFlow* doesn't own, perhaps alongside files
    of other accessions that haven't been processed yet. ``--unlink-source`` is
    deprecated and has no effect: each file collated is always moved out of the input,
    one by one, and the others stay (see :ref:`source-folder-accession-runs`).
``collate orthanc``
    Not yet implemented: the studies stay in Orthanc, and the processed label stops
    them being collated again (see :doc:`sources/orthanc`).
``label``, ``deidentify`` and ``package``
    The input is a staging directory that an earlier stage wrote, so there are two
    modes:

    * ``all`` removes the files that were present when the accession was loaded, then
      any directories left empty.
    * ``keep-metadata`` removes only the files inside the loaded resource directories,
      leaving the accession's and acquisitions' ``__METADATA__.json`` behind, a
      metadata-only *skeleton* that can still be loaded. ``collate folder`` keeps the
      same skeleton of each accession it delivers in its metadata store, which is what
      secondary files that turn up later are matched to (see
      :ref:`source-folder-secondary`).

The files to remove are recorded when the accession is loaded, so a file that arrives
while the stage is running stays for its next run, and a resource directory that arrives
after the load stays in place. The input is only removed once the output has been saved
successfully; if processing or saving fails, the input stays. Files that an earlier stage
has published must not be changed or replaced afterwards: a replacement at a recorded
path is outside this contract.


.. _concepts-looping:

Running continuously and handling errors
----------------------------------------

Every stage except ``check-store`` takes ``--loop <seconds>``: instead of running once
and exiting, the command runs again every ``<seconds>`` seconds, timed from the start of
one run to the start of the next, picking up whatever has arrived in its input since.
See :doc:`deployment` for running the stages as services.

``--wait-period <seconds>`` (on the sources and stores) skips anything modified more
recently than that, so that files that are still being transferred aren't processed
partially. Skipped accessions are picked up by a later run.

An error processing one accession (a bad file, a missing field, a dropped connection) is
logged, and the stage moves on to the next one. The failed accession's input stays, so
it is tried again on the next run. ``--raise-errors`` raises the first error instead,
which is useful for debugging, so it can't be combined with ``--loop``.
