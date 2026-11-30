.. _stages:

Stages
======

Between collating the files from a :ref:`source <sources>` and depositing them in a
:ref:`data store <stores>`, these stages work the same way whatever the source and
store. Each reads the staging directory written by the stage before it and writes its
own (see :ref:`concepts-accession-flows`):

:doc:`attach`
    Links in files that don't carry the metadata to collate them by, e.g. raw PET
    list-mode files, using a naming convention they share with the files that do.
:doc:`label`
    Labels each accession with a project, subject and session, which every data store
    names it from, with ``label xnat``. Only needed for sources that don't label their
    accessions themselves, as ``collate folder`` does.
:doc:`deidentify`
    Strips patient-identifying information, with recipes chosen per project and file
    format, and optionally keeps a mapping to reverse it.
:doc:`package`
    Converts resources into the forms the data store needs, e.g. a zip archive and a
    sample file, after de-identification has worked on the unpacked files.
:doc:`annotate`
    Copies metadata fields into the accession's fields, which the data store records
    alongside it, e.g. as XNAT custom variables.

Only ``label`` is needed in every accession flow. A typical order is::

    collate → [attach] → label → [annotate] → [deidentify] → [package] → store

``attach`` can run at any point after ``collate``, but before ``deidentify`` if its
pattern relies on identifying metadata (see :doc:`attach`). ``annotate`` usually runs
before ``deidentify``, which drops most of the metadata it reads. But ``deidentify``
doesn't de-identify the fields, so only extract fields that can't identify the subject,
or coarser values derived from them (see :doc:`annotate`).

.. figure:: /_static/images/diagrams/accessionflow-stages.svg
   :alt: What each stage does to an accession, from unsorted input files to the repository
   :width: 100%
   :align: center
   :figclass: only-light

.. figure:: /_static/images/diagrams/accessionflow-stages-dark.svg
   :alt: What each stage does to an accession, from unsorted input files to the repository
   :width: 100%
   :align: center
   :figclass: only-dark
