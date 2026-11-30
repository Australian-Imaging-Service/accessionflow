.. _store-folder:

Folder store
============

The ``folder`` data store deposits accessions in nested folders,
``<root>/<project>/<subject>/<session>/``, on a local path, a mount, or a remote file
system such as S3 or SFTP. Like every store, it names an accession from its project,
subject and session labels (see :ref:`concepts-labels`), e.g. as ``collate folder``
gives them:

.. code-block:: console

    $ accessionflow collate folder /data/incoming /data/staging/collated \
        --project StudyID

    $ accessionflow store folder /data/staging/collated s3://my-bucket/archive

    $ accessionflow check-store folder /data/staging/collated s3://my-bucket/archive

A label is used as the folder's name as it is: one that isn't a valid folder name (empty,
``.``, ``..``, or holding ``/`` or ``\``) is refused, not escaped, so the folders always
match the labels. Labels made from metadata are already escaped, so only a constant
label can be refused.


Labelling with levels (deprecated)
----------------------------------

``label folder`` names a folder store's levels, in order from the top, along with the
metadata field each one is labelled from (see :ref:`concepts-specifiers`), and the
folder store keeps that hierarchy:

.. code-block:: console

    $ accessionflow label folder /data/staging/collated /data/staging/labelled \
        --level site SiteID \
        --level subject PatientID \
        --level visit '{StudyDate:%Y%m%d}'


* ``--level <name> <field>`` — a level of the hierarchy and the field it is labelled
  from. Repeat it for each level, from the top. Required. In the ``ACFLOW_LEVELS``
  environment variable, give the pairs separated by spaces
* ``--constant-label <name> <value>`` — fix the label of a level for everything the
  command labels, e.g. ``--constant-label site SYDNEY``. Repeatable
* ``--acquisition <field>`` — the field each acquisition is described by, which names
  its folder. Defaults to ``SeriesDescription``

.. deprecated:: Phase 1 (store-neutral labels)

   ``label folder --level``, ``--constant-label`` and ``--acquisition`` are
   deprecated: every accession is labelled with a project, subject and session,
   whatever store it is going to. ``label folder`` makes them from the levels: the
   first level is the project, the last the session, and the ones in between, joined
   by ``-``, the subject (with one level, it is all three; with two, the subject is the
   session). The levels' labels are kept in the accession's metadata
   (``__store_levels__``), and ``store folder`` still builds the folders of the levels
   from them.

See :doc:`/stages/label` for the options every ``label`` subcommand shares.


Layout
------

Each accession is deposited as:

.. code-block:: text

    <root>/<project>/<subject>/<session>/<acq-id>.<acq-description>/<resource>/<files...>
                                                                             /__MANIFEST__.json
    <root>/<project>/<subject>/<session>/__FIELDS__.json

An accession labelled by the deprecated ``label folder --level`` is deposited under the
folders of its levels instead, e.g. ``<root>/<site>/<subject>/<visit>/...``.

The resources' manifests (the checksums of their files) and the accessions' fields (see
:doc:`/stages/annotate`) are deposited with them, but not their metadata. Each
manifest is written after the files it lists, so a resource with a manifest is
complete: depositing again skips resources that are already there, and finishes any
that an interrupted run left without one. A resource that is already in the store with
different files is reported as an error, unless ``--overwrite`` is given.


Remote file systems
-------------------

``DEST`` is a path or an `fsspec <https://filesystem-spec.readthedocs.io>`_ URL, e.g.
``/mnt/archive``, ``s3://bucket/archive`` or ``sftp://host/archive``. Remote file
systems need their fsspec package, installed with the ``s3`` or ``ssh`` extra, e.g.
``python3 -m pip install accessionflow[s3]``. Options for them, such as credentials, are
given with ``--storage-option <key> <value>``, e.g. ``--storage-option anon true``;
values that are JSON are decoded.


Checking the store
------------------

``check-store folder`` takes the same ``STAGED`` and ``DEST`` arguments and storage
options as ``store folder``. It reads every file back from the store to compare their
checksums with the staged manifests, or with ``--sizes-only`` just compares their sizes,
which is much cheaper. It logs every resource that is missing, incomplete or different,
and exits with a non-zero status if there are any.
