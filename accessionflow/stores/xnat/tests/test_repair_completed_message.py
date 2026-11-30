"""The completed-repair line, and the two phrases it must NOT contain.

Downstream alert rules (the AIS-Edge charts) report a repair ATTEMPT on
"Repaired <N> incomplete resource", which store() logs before the verdict,
and an upload on "Successfully uploaded all files in". This line exists so an
alert can say a repair COMPLETED, and store() logs it only after a clean
verdict. If it contained either phrase, a completion would be counted as a new
attempt, or reported as an ordinary upload.

As with test_incomplete_resource_alerting.py, this pins the code to itself:
the rules live in another repository. Rewording the line needs the rules
changed with it.
"""

import re

from accessionflow.model.tests.staged import (
    staged_dirname,
)
from accessionflow.stores.xnat.api.store_api import repair_completed_message

SESSION_NAME = staged_dirname()

# What the downstream rules match. This line must stay clear of both.
ATTEMPT_FILTER = re.compile(r"Repaired [0-9]+ incomplete resource")
UPLOAD_FILTER = "Successfully uploaded all files in"


def test_no_repair_no_line() -> None:
    assert repair_completed_message(SESSION_NAME, []) is None


def test_line_names_the_session_and_every_resource_in_order() -> None:
    msg = repair_completed_message(
        SESSION_NAME,
        [f"{SESSION_NAME}:2-t2:DICOM", f"{SESSION_NAME}:1-t1:DICOM"],
    )
    assert msg is not None
    assert msg.startswith(
        f"Completed repair of 2 incomplete resource(s) on XNAT in '{SESSION_NAME}'"
    )
    assert msg.index("1-t1") < msg.index("2-t2"), "resources are listed sorted"


def test_line_is_neither_an_attempt_nor_an_upload() -> None:
    msg = repair_completed_message(SESSION_NAME, ["proj:subj:sess:1-t1:DICOM"])
    assert msg is not None
    assert not ATTEMPT_FILTER.search(msg), (
        "the downstream attempt alert would count this completion as a new attempt"
    )
    assert UPLOAD_FILTER not in msg, (
        "a completed repair would be reported as an ordinary upload"
    )
