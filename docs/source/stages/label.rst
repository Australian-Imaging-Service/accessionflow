.. _stage-label:

Label
=====

``label xnat`` reads collated accessions that haven't been labelled yet, labels each
with a project, subject and session from its metadata, and writes them to
``OUTPUT_DIR``, each in a directory named by a hash of its labels (see
:ref:`concepts-labels` and :ref:`concepts-staging`). The labels are the same whatever
store the accessions are going to: each store names them from the labels when it stores
them, so ``label xnat`` labels for the folder store too.

``collate folder`` labels its accessions itself, so they skip this stage. It is for the
accessions of sources that don't, e.g. ``collate orthanc``:

.. code-block:: console

    $ accessionflow label xnat /data/staging/collated /data/staging/labelled

* ``INPUT_DIR`` — the ``collate`` output directory, or the output of ``attach`` if it
  ran after ``collate`` (``ACFLOW_INPUT_DIR``)
* ``OUTPUT_DIR`` — where the labelled accessions are written (``ACFLOW_OUTPUT_DIR``)

Each label is taken from a metadata field, or composed from several with a format
string, e.g. ``--subject '{PatientID}_{StudyDate:%Y}'`` (see
:ref:`concepts-specifiers`). This is the part of an accession flow most likely to need
adjusting for each site, since instruments populate different fields:

* ``--project``, ``--subject`` and ``--session`` take the field each label is made from,
  with defaults for DICOM (see :ref:`store-xnat-label`)
* ``--constant-project-id`` fixes the project for everything a command labels

Labelling also describes each acquisition, with ``--scan``, from ``SeriesDescription``
by default. An acquisition whose description can't be resolved is left without one.

``label folder`` is deprecated. Its ``--level <name> <field>`` options name the folder
levels of a folder store, from the top, ``--constant-label <name> <value>`` fixes any of
them and ``--acquisition`` describes each acquisition. It labels the accession with a
project, subject and session made from the levels: the first level is the project, the
last the session, and the ones in between, joined by ``-``, the subject (with one level,
it is all three; with two, the subject is the session). The levels are kept in the
accession's metadata for ``store folder`` (see :ref:`store-folder`).

An accession whose labels can't all be resolved is saved under ``__invalid__`` rather
than dropped (see :ref:`concepts-invalid`). ``--unlink-source`` removes the collated
input once an accession has been labelled (see :ref:`concepts-unlink-source`), and
``--loop`` keeps the stage running (see :ref:`concepts-looping`).


.. _stage-label-include:

Routing datatypes through separate labelling pathways
-----------------------------------------------------

Use repeatable ``--include`` options when different datatypes from one collated accession
need different labels, e.g. different projects. Each ``label`` command reads the same
collated input and writes only the matching resources:

.. code-block:: console

    $ accessionflow label xnat /data/staging/collated /data/staging/dicom-labelled \
        --include medimage/dicom-series --constant-project-id DICOM_PROJECT

    $ accessionflow label xnat /data/staging/collated /data/staging/report-labelled \
        --include application/pdf --constant-project-id REPORT_PROJECT

Multiple ``--include`` options match any of their datatypes. Filtering by datatype can't
be combined with ``--unlink-source``, because the collated data must remain available to
every labelling pathway.
