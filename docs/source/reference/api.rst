.. _api:

API
===

The following functions mirror the command-line tools, and can be called from a Python
workflow to run the same stages (see :doc:`/developer/data_model`).


Collate
~~~~~~~

Collating is a run per source, which delivers accession runs, then combining the
accession runs of each session into one accession (see
:ref:`source-folder-accession-runs`). Secondary files, which can't be labelled on their
own, are collated likewise, matched to the primary accessions' metadata (see
:ref:`source-folder-secondary`). The Orthanc source's ``collate`` is renamed, as
the folder source's was, when it moves onto the same steps.

.. autofunction:: accessionflow.sources.folder.api.collate_primary_accession_run

.. autofunction:: accessionflow.sources.orthanc.api.collate

.. autofunction:: accessionflow.api.combine_primary_accession_runs

.. autofunction:: accessionflow.sources.folder.api.collate_secondary_accession_run

.. autofunction:: accessionflow.api.combine_secondary_accession_runs


Stages
~~~~~~

.. autofunction:: accessionflow.api.label

.. autofunction:: accessionflow.api.deidentify

.. autofunction:: accessionflow.api.package

.. autofunction:: accessionflow.api.annotate_api.annotate


Data stores
~~~~~~~~~~~

.. autofunction:: accessionflow.stores.folder.api.store

.. autofunction:: accessionflow.stores.folder.api.check_store

.. autofunction:: accessionflow.stores.xnat.api.store

.. autofunction:: accessionflow.stores.xnat.api.check_store


Model classes
~~~~~~~~~~~~~

These classes represent an accession as it moves through the stages: an accession
contains acquisitions, each of which contains one or more resources, e.g. the original
DICOM files and a derived NIfTI conversion (see :ref:`concepts-model`).

.. autoclass:: accessionflow.model.accession.Accession
    :members: uid, labels, name, acquisitions, session_resources, run_uid,
        metadata, fields, label, resolve_labels, describe_acquisitions, deidentify,
        save, load, unlink, copy_metadata_skeleton

.. autoclass:: accessionflow.model.acquisition.Acquisition
    :members: id, type, resources, attached, metadata, save, load

.. autoclass:: accessionflow.model.resource.Resource
    :members: name, fileset, checksums, acquisition, metadata, save, load

.. autofunction:: accessionflow.model.accession.recipe_formats_for


Plugin configuration
~~~~~~~~~~~~~~~~~~~~

.. autoclass:: accessionflow.model.source.Source

.. autoclass:: accessionflow.model.store.Store
