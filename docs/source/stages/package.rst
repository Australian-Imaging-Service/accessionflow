.. _stage-package:

Package
=======

``package`` replaces the resources that match each ``--output-resource`` source spec
with one or more named outputs, each a conversion or a copy of its source. Run it after
:doc:`deidentify` when the data store needs derived resources but de-identification
should work on the unpacked source. Every output is produced directly from its source,
rather than from another output, so an archive and a sample can be produced
independently without reopening the archive. Outputs can have different source
datatypes, so one run can package several kinds of resource.

.. code-block:: console

    $ accessionflow package INPUT_DIR OUTPUT_DIR \
        --output-resource <source-spec> <target-spec> <label> [-o ...]

* ``INPUT_DIR`` — normally the output of ``deidentify``
* ``OUTPUT_DIR`` — where the packaged accessions are written; point ``store`` at it
* ``--output-resource <source-spec> <target-spec> <label>`` (``-o``) — a resource to
  produce from each matching source. Repeatable. Each output names its own source, so
  one run can package several datatypes.

  * ``<source-spec>`` — the datatype of the resources to convert. A path regular
    expression after ``:`` restricts which resources match, e.g.
    ``medimage/dicom-series:.*mprage_.*``. A union such as ``a|b`` is allowed if every
    member converts to the target.
  * ``<target-spec>`` — the datatype to convert to, which must be a single datatype.
    Converter options go after the target type, e.g.
    ``application/zip:allowZip64=false``. Use ``copy`` to pass the source through
    unchanged, which keeps the original alongside the conversions.
  * ``<label>`` — the label of the output resource.

The input stays untouched unless ``--unlink-source`` is given (see
:ref:`concepts-unlink-source`), and a packaged accession only appears in the output once
every conversion and manifest has been written successfully. ``--on-resource-clash``
decides what happens when an output label clashes with another resource of the same
acquisition. When a package made again (e.g. with a late series) meets its older copy
on XNAT, the ``--on-resource-clash`` option of the store stage decides (see
:ref:`store-xnat-clashes`).

The accession's fields (see :doc:`annotate`) are carried through to the output
unchanged.


Example: a DICOM archive and a sample
-------------------------------------

With the Australian Imaging Service fileformat packages installed, a de-identified DICOM
directory can become a zip in XNAT's ``DICOM-zip`` resource and a single DICOM file in
the resource XNAT chooses from its SOP class (``DICOM`` for primary images,
``secondary`` for other DICOM), without reopening the zip.

Collate this workflow using ``medimage/dicom-dir``. Each input directory must contain
only one series and the files intended for its archive. Use ``--recursive`` if the
series directories are nested below the input path:

.. code-block:: console

    $ accessionflow collate folder /data/incoming /data/staging/collated \
        --datatype medimage/dicom-dir --recursive

``deidentify`` uses a ``medimage/dicom-dir`` recipe if there is one, and otherwise the
``medimage/dicom-series`` recipe and transforms. After labelling and de-identifying the
collated accessions, package them with the generic FileFormats ZIP converter:

.. code-block:: console

    $ accessionflow package /data/staging/deidentified /data/staging/packaged \
        --output-resource medimage/dicom-dir \
            medimage/dicom-dir+zip:compression=ZIP_STORED DICOM-zip \
        --output-resource 'medimage/dicom-dir:.*mprage.*' \
            medimage/vnd.australianimagingservice.dicom-sample auto

The path regex after ``:`` in the second source spec is matched from the start of the
resource's full path (``re.match``), or of its parent directory when the resource has
several paths. ``.*mprage.*`` limits that output to resources with ``mprage`` anywhere
in the path, so only the MPRAGE series get a sample, while every DICOM directory is
still zipped. Start a pattern with ``.*`` to match anywhere in the path, and quote the
source spec so the shell doesn't expand it.

Packaging rejects samples from different DICOM studies in one accession. When it is
deposited with ``store xnat``, the scan is created from the sample's SOP class, the
archive is recorded as ``ZIP`` and the sample as ``DICOM``.

``package`` can also generate the snapshots XNAT shows for each scan, see
:ref:`store-xnat-snapshots`.
