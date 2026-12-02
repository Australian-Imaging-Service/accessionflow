.. _stage-attach:

Attach (deprecated)
===================

.. deprecated:: Phase 1d of the Prefect migration

   ``accessionflow attach`` no longer attaches files. Secondary files, which don't
   carry the metadata to collate them by (e.g. raw PET list-mode files), are now
   collated by ``collate folder`` with its ``--secondary-*`` options, which match them
   to the accessions it combines, through its metadata store (see
   :ref:`source-folder-secondary`).

The command still accepts its arguments and options, so existing scripts don't fail to
parse, but it exits with an error that shows how to move them onto ``collate folder``
(see :ref:`source-folder-from-attach`). The metadata-only ``__metadata__/<name>.yaml``
files it read from a staging directory are no longer used, and can be deleted.
