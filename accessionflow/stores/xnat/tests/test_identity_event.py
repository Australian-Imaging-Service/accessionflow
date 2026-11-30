"""Identity refusals have a stable alert signal and never mutate XNAT."""

from unittest import mock

import pytest

from accessionflow.exceptions import SessionIdentityRefused
from accessionflow.model.tests.staged import (
    make_staged_dir,
    staged_dirname,
)
from accessionflow.stores.xnat.api.store_api import store
from accessionflow.stores.xnat.remotes import XnatLocalSessionListing
from accessionflow.stores.xnat.tests.test_upload_cache_invalidation import (
    FakeRepo,
)

SESSION_NAME = staged_dirname()


@pytest.mark.parametrize("raise_errors", [False, True])
@pytest.mark.parametrize("identity", [False, True])
def test_only_identity_refusal_emits_identity_event(
    tmp_path, caplog, raise_errors, identity
):
    make_staged_dir(tmp_path)
    events = []
    error = (SessionIdentityRefused if identity else ValueError)("synthetic refusal")
    with mock.patch.object(XnatLocalSessionListing, "all_uploaded", side_effect=error):
        if raise_errors:
            with pytest.raises(type(error)):
                store(str(tmp_path), FakeRepo(events), wait_period=0, raise_errors=True)
        else:
            assert len(store(str(tmp_path), FakeRepo(events), wait_period=0)) == 1
    alerts = [
        r for r in caplog.records if getattr(r, "event", "") == "xnat_identity_refused"
    ]
    assert len(alerts) == int(identity)
    if identity:
        assert alerts[0].session == SESSION_NAME
    assert events == []
