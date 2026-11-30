.. _quick-start:

Quick start
===========

This walks through a small accession flow on a synthetic sample DICOM series, so you don't
need real patient data to follow along. The series is collated and labelled with a
project, subject and session once, then deposited twice from the same staged copy:
first in a folder store on your own disk, which needs no server, then in an XNAT
project. Only the ``store`` subcommand changes between the two, since the labels don't
depend on where the data is going.

See :doc:`concepts` for what each stage does, and :doc:`reference/cli` for every option.


1. Install
----------

.. code-block:: console

    $ python3 -m pip install accessionflow medimages4tests

`medimages4tests <https://github.com/Australian-Imaging-Service/medimages4tests>`_
generates synthetic DICOM series for exactly this kind of test-drive.


2. Get some sample data
-----------------------

.. code-block:: console

    $ python3 -c "
    from medimages4tests.dummy.dicom.mri.t1w.siemens.skyra.syngo_d13c import get_image
    print(get_image())
    "

This prints the path to a directory of DICOM files for a synthetic T1-weighted MRI
scan (downloaded and cached the first time it's run). Substitute your own directory of
DICOM files if you have some handy.


3. Collate
----------

``collate`` consumes its input, moving each file out of the input directory as it
collates it, so collate a copy of the sample rather than the cached original:

.. code-block:: console

    $ cp -r /path/to/dicom/series /tmp/quickstart/incoming

    $ accessionflow collate folder /tmp/quickstart/incoming /tmp/quickstart/staged \
        --constant-project-id QUICKSTART --session StudyInstanceUID

DICOM files are grouped into an accession per study (``StudyInstanceUID``) and an
acquisition per series (``SeriesNumber``) by default. Each accession is labelled as it
is collated, with a project, subject and session taken from its metadata. The sample
data doesn't populate ``StudyComments`` or ``AccessionNumber``, the fields used for the
project and session by default, so the project is fixed (``--constant-project-id``)
and the session taken from the ``StudyInstanceUID`` instead (see :doc:`stores/xnat`
for the defaults).

``/tmp/quickstart/staged`` now holds one accession, ``6ccca774af6dd3be_combined``. Its
name is a hash of its labels, so it holds no patient details, and the labels are saved
in its metadata (see :ref:`concepts-staging`):

.. code-block:: console

    $ jq -c .__labels__ /tmp/quickstart/staged/*/__METADATA__.json
    {"project":"QUICKSTART","subject":"Session_Label","session":"1_2_826_0_1_3680043_8_498_35939304416003656006618747446767853539"}

(The labels are escaped: anything but letters, digits, ``_`` and ``-`` becomes ``_``.)
The accession was combined straight away because ``--wait-period`` defaults to 0; with
a wait period, each run's accessions wait in ``staged/__runs__`` until no new data has
arrived for them for that long.


4. Deposit in a folder store
----------------------------

A folder store files each accession under its project, subject and session:

.. code-block:: console

    $ accessionflow store folder /tmp/quickstart/staged /tmp/quickstart/archive

    $ accessionflow check-store folder /tmp/quickstart/staged /tmp/quickstart/archive

``/tmp/quickstart/archive`` now holds the series in a folder per label, then per
acquisition and resource, with a manifest of the files' checksums:

.. code-block:: text

    archive/
        QUICKSTART/                            # project
            Session_Label/                     # subject (PatientID)
                1_2_826_0_1_3680043_.../       # session (StudyInstanceUID)
                    2.t1_mprage_sag_p2_iso_1/  # acquisition: <SeriesNumber>.<SeriesDescription>
                        DICOM/                 # resource
                            0.dcm  1.dcm  ...
                            __MANIFEST__.json

``check-store folder`` reads every file back and reports anything missing or
different. The destination could just as well be an S3 bucket
(``s3://my-bucket/archive``) — see :doc:`stores/folder`.


5. Deposit in XNAT
------------------

If you already have an XNAT instance, skip the next command. Otherwise,
`xnat4tests <https://github.com/Australian-Imaging-Service/xnat4tests>`_ can launch a
disposable XNAT instance in a Docker container:

.. code-block:: console

    $ python3 -m pip install xnat4tests
    $ xnat4tests start

This starts XNAT at ``http://localhost:8080`` with the credentials ``admin``/``admin``.
Either way, log in to the web interface and create a project named ``QUICKSTART``, the
project the accession was labelled with — *AccessionFlow* doesn't create projects
itself. Then deposit the same staged accession:

.. code-block:: console

    $ accessionflow store xnat /tmp/quickstart/staged http://localhost:8080 \
        --user admin --password admin

    $ accessionflow check-store xnat /tmp/quickstart/staged http://localhost:8080 \
        --user admin --password admin

Open ``QUICKSTART`` in the XNAT web interface and you should see a new subject and
session containing the uploaded scan.


Next steps
----------

* :doc:`stages/deidentify` — strip patient-identifying data before it is deposited
* :doc:`sources/orthanc` — collate straight from an Orthanc server instead of a folder
* :doc:`deployment` — leave the stages running continuously
