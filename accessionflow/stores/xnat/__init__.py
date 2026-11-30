"""Support for labelling sessions for, and uploading them to, XNAT repositories"""

from accessionflow.model.store import Store

STORE = Store(
    name="xnat",
    title="XNAT",
    # A scan can hold several resources, e.g. the DICOM files and a NIfTI conversion
    multiple_resources=True,
)

__all__ = ["STORE"]
