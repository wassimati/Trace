"""TEN-08 through the real app and PostgreSQL: links for an approved decision, the public
acknowledgement (once, kept on repeat), expiry, unknown tokens, tenant isolation."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

from sqlalchemy import text

from app.notifications.links import AcknowledgementStore, token_hash
from app.platform.errors import Conflict, NotFound
from tests.platform.test_decisions import approve, best, body, ready  # noqa: F401


@pytest.fixture()
def decided(client, ready, engines):  # noqa: F811
    r = approve(
        client,
        ready["tenant"],
        ready["cookies"],
        body(ready["view"], best(ready["view"]), "ack-dec-1"),
    )
    assert r.status_code == 201, r.text
    _, migrator = engines
    with migrator.begin() as c:
        drivers = set(
            c.execute(
                text("SELECT record_id FROM network_records WHERE entity = 'drivers'")
            ).scalars()
        )
        assert {"D-03", "D-02"} <= drivers  # from the demo network
        actor = c.execute(text("SELECT approved_by FROM decisions LIMIT 1")).scalar_one()
    return {**ready, "decision": r.json()["decision_id"], "actor": actor}


def ack(client, token):
    return client.post(f"/api/v2/acknowledgements/{token}")


def test_link_acknowledged_once_and_kept_on_repeat(client, decided, engines):
    store = AcknowledgementStore(engines[0])
    links = store.issue(
        decided["tenant"], decided["decision"], ["D-03", "D-02"], actor=decided["actor"]
    )
    assert [link.driver_id for link in links] == ["D-02", "D-03"]

    _, migrator = engines
    with migrator.begin() as c:
        stored = set(c.execute(text("SELECT token_hash FROM acknowledgements")).scalars())
    assert stored == {token_hash(link.token) for link in links}  # only the hash is kept

    first = ack(client, links[0].token)
    assert first.status_code == 200, first.text
    assert first.json()["acknowledged"] is True
    again = ack(client, links[0].token)
    assert again.json()["at"] == first.json()["at"]

    status = {
        s.driver_id: s.acknowledged_at for s in store.status(decided["tenant"], decided["decision"])
    }
    assert status["D-02"] is not None and status["D-03"] is None
    with migrator.begin() as c:
        actions = list(
            c.execute(
                text("SELECT action FROM audit_log WHERE action LIKE 'acknowledgement.%'")
            ).scalars()
        )
    assert actions == ["acknowledgement.links_issued"]


def test_expired_unknown_and_malformed_tokens(client, decided, engines):
    store = AcknowledgementStore(engines[0])
    past = datetime.now(UTC) - timedelta(hours=2)
    (old,) = store.issue(
        decided["tenant"], decided["decision"], ["D-03"], actor=decided["actor"], hours=1, now=past
    )
    r = ack(client, old.token)
    assert r.status_code == 410 and r.json()["error"]["code"] == "GONE"
    assert ack(client, "ack." + "x" * 43).status_code == 404
    assert ack(client, "not-a-link").status_code == 404


def test_one_link_per_driver_known_drivers_approved_decisions_only(decided, engines):
    store = AcknowledgementStore(engines[0])
    t, d, actor = decided["tenant"], decided["decision"], decided["actor"]
    store.issue(t, d, ["D-03"], actor=actor)
    with pytest.raises(Conflict):
        store.issue(t, d, ["D-03", "D-02"], actor=actor)
    with pytest.raises(NotFound):
        store.issue(t, d, ["D-99"], actor=actor)
    import uuid

    with pytest.raises(NotFound):
        store.issue(t, uuid.uuid4(), ["D-02"], actor=actor)


def test_other_tenant_cannot_issue_or_read(decided, engines, tenants):
    store = AcknowledgementStore(engines[0])
    store.issue(decided["tenant"], decided["decision"], ["D-03"], actor=decided["actor"])
    other = tenants[1]
    with pytest.raises(NotFound):
        store.issue(other, decided["decision"], ["D-03"], actor=decided["actor"])
    assert store.status(other, decided["decision"]) == []
    with engines[0].begin() as c:  # no tenant context: RLS hides every row
        assert c.execute(text("SELECT count(*) FROM acknowledgements")).scalar_one() == 0
