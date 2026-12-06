"""TEN-08 through the real app and PostgreSQL: links for an approved decision, the public
acknowledgement (token in the body, once, kept on repeat), expiry, revocation, reissue,
audit, rate limit, unknown tokens and tenant isolation (contract D-77, requirements D-78)."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

from sqlalchemy import text

from app.api.v2.notifications_api import ACK_RATE_PER_MINUTE
from app.notifications.links import AcknowledgementStore, token_hash
from app.platform.errors import Conflict, NotFound
from tests.platform.test_decisions import approve, best, body, ready, url  # noqa: F401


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
    return client.post("/api/v2/acknowledgements", json={"token": token})


def links_url(d) -> str:
    return url(d["tenant"], f"decisions/{d['decision']}/acknowledgement-links")


def audit_actions(engines) -> list[str]:
    _, migrator = engines
    with migrator.begin() as c:
        return list(
            c.execute(
                text(
                    "SELECT action FROM audit_log WHERE action LIKE 'acknowledgement.%' ORDER BY id"
                )
            ).scalars()
        )


# ------------------------------------------------------------------ public acknowledgement


def test_link_acknowledged_once_kept_on_repeat_and_audited(client, decided, engines):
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
    assert first.headers["cache-control"] == "no-store"
    again = ack(client, links[0].token)
    assert again.json()["at"] == first.json()["at"]

    status = {
        s.driver_id: s.acknowledged_at for s in store.status(decided["tenant"], decided["decision"])
    }
    assert status["D-02"] is not None and status["D-03"] is None
    # issuing and the (first) acknowledgement are audited; the repeat is not a new event
    assert audit_actions(engines) == [
        "acknowledgement.links_issued",
        "acknowledgement.acknowledged",
    ]
    with migrator.begin() as c:
        entries = c.execute(
            text("SELECT actor, data::text AS data FROM audit_log WHERE action LIKE 'ack%'")
        ).all()
    for entry in entries:  # never the token, in any audit entry
        assert all(link.token not in entry.data for link in links)
        assert all(link.token.removeprefix("ack.") not in entry.data for link in links)
    assert entries[1].actor == "driver:D-02"


def test_token_in_the_path_is_not_accepted(client, decided, engines):
    (link,) = AcknowledgementStore(engines[0]).issue(
        decided["tenant"], decided["decision"], ["D-03"], actor=decided["actor"]
    )
    r = client.post(f"/api/v2/acknowledgements/{link.token}")
    assert r.status_code in (404, 405)
    assert ack(client, link.token).status_code == 200  # the body form works


def test_expired_unknown_and_malformed_tokens(client, decided, engines):
    store = AcknowledgementStore(engines[0])
    past = datetime.now(UTC) - timedelta(hours=2)
    (old,) = store.issue(
        decided["tenant"], decided["decision"], ["D-03"], actor=decided["actor"], hours=1, now=past
    )
    r = ack(client, old.token)
    assert r.status_code == 410 and r.json()["error"]["code"] == "GONE"
    assert r.json()["error"]["details"]["reason"] == "expired"
    assert ack(client, "ack." + "x" * 43).status_code == 404
    assert ack(client, "not-a-link").status_code == 404
    assert client.post("/api/v2/acknowledgements", json={}).status_code == 422
    assert ack(client, "ack." + "x" * 200).status_code == 422


def test_public_endpoint_is_rate_limited_per_client(client, decided, engines):
    codes = [ack(client, "ack." + "y" * 43).status_code for _ in range(ACK_RATE_PER_MINUTE)]
    assert set(codes) == {404}
    r = ack(client, "ack." + "y" * 43)
    assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"


# ------------------------------------------------------------------ issue, list, revoke (API)


def test_issue_list_revoke_and_reissue_through_the_api(client, decided, engines):
    cookies = decided["cookies"]
    r = client.post(links_url(decided), json={"driver_ids": ["D-03"]}, headers=cookies)
    assert r.status_code == 201, r.text
    assert r.headers["cache-control"] == "no-store"
    (issued,) = r.json()["links"]
    assert issued["token"].startswith("ack.") and issued["driver_id"] == "D-03"

    listed = client.get(links_url(decided), headers=cookies)
    assert listed.status_code == 200
    (row,) = listed.json()
    assert row["state"] == "PENDING" and row["link_id"] == issued["link_id"]
    assert "token" not in row and issued["token"] not in listed.text

    # a live duplicate is refused, a retry included
    dup = client.post(links_url(decided), json={"driver_ids": ["D-03"]}, headers=cookies)
    assert dup.status_code == 409 and dup.json()["error"]["details"]["drivers"] == ["D-03"]

    gone = client.delete(f"{links_url(decided)}/{issued['link_id']}", headers=cookies)
    assert gone.status_code == 204
    again = client.delete(f"{links_url(decided)}/{issued['link_id']}", headers=cookies)
    assert again.status_code == 204  # repeatable
    r = ack(client, issued["token"])
    assert r.status_code == 410 and r.json()["error"]["details"]["reason"] == "revoked"

    # reissue after revocation
    new = client.post(links_url(decided), json={"driver_ids": ["D-03"]}, headers=cookies)
    assert new.status_code == 201, new.text
    states = [
        (s["link_id"], s["state"]) for s in client.get(links_url(decided), headers=cookies).json()
    ]
    assert states == [
        (issued["link_id"], "REVOKED"),
        (new.json()["links"][0]["link_id"], "PENDING"),
    ]
    assert audit_actions(engines) == [
        "acknowledgement.links_issued",
        "acknowledgement.link_revoked",
        "acknowledgement.links_issued",
    ]


def test_reissue_after_expiry_and_acknowledged_link_cannot_be_revoked(client, decided, engines):
    store = AcknowledgementStore(engines[0])
    t, d, actor = decided["tenant"], decided["decision"], decided["actor"]
    past = datetime.now(UTC) - timedelta(hours=2)
    (old,) = store.issue(t, d, ["D-03"], actor=actor, hours=1, now=past)
    (new,) = store.issue(t, d, ["D-03"], actor=actor)  # the expired link does not block
    assert ack(client, old.token).status_code == 410
    assert ack(client, new.token).status_code == 200
    states = {s.link_id: s.state for s in store.status(t, d)}
    assert states == {old.link_id: "EXPIRED", new.link_id: "ACKNOWLEDGED"}

    r = client.delete(f"{links_url(decided)}/{new.link_id}", headers=decided["cookies"])
    assert r.status_code == 409  # the receipt is kept
    assert ack(client, new.token).status_code == 200


def test_issue_preconditions(decided, engines, client):
    store = AcknowledgementStore(engines[0])
    t, d, actor = decided["tenant"], decided["decision"], decided["actor"]
    store.issue(t, d, ["D-03"], actor=actor)
    with pytest.raises(Conflict):
        store.issue(t, d, ["D-03", "D-02"], actor=actor)
    with pytest.raises(NotFound):
        store.issue(t, d, ["D-99"], actor=actor)
    with pytest.raises(NotFound):
        store.issue(t, uuid.uuid4(), ["D-02"], actor=actor)
    cookies = decided["cookies"]
    dupes = client.post(links_url(decided), json={"driver_ids": ["D-02", "D-02"]}, headers=cookies)
    assert dupes.status_code == 422
    too_long = client.post(
        links_url(decided), json={"driver_ids": ["D-02"], "hours": 73}, headers=cookies
    )
    assert too_long.status_code == 422
    no_csrf = client.post(
        links_url(decided), json={"driver_ids": ["D-02"]}, headers={"Cookie": cookies["Cookie"]}
    )
    assert no_csrf.status_code == 403
    unknown = url(t, f"decisions/{uuid.uuid4()}/acknowledgement-links")
    assert client.get(unknown, headers=cookies).status_code == 404
    assert (
        client.get(
            url(t, "decisions/not-a-uuid/acknowledgement-links"), headers=cookies
        ).status_code
        == 404
    )


def test_permissions(client, decided, member):
    reader = member(decided["tenant"], ["decision:read"])
    assert client.get(links_url(decided), headers=reader).status_code == 200
    r = client.post(links_url(decided), json={"driver_ids": ["D-03"]}, headers=reader)
    assert r.status_code == 403
    r = client.delete(f"{links_url(decided)}/{uuid.uuid4()}", headers=reader)
    assert r.status_code == 403


# ------------------------------------------------------------------ tenant isolation


def test_other_tenant_cannot_issue_list_or_revoke(client, decided, engines, tenants, member):
    store = AcknowledgementStore(engines[0])
    (link,) = store.issue(decided["tenant"], decided["decision"], ["D-03"], actor=decided["actor"])
    other = tenants[1]
    with pytest.raises(NotFound):
        store.issue(other, decided["decision"], ["D-03"], actor=decided["actor"])
    with pytest.raises(NotFound):
        store.status(other, decided["decision"])
    with pytest.raises(NotFound):
        store.revoke(other, decided["decision"], link.link_id, actor=decided["actor"])
    with engines[0].begin() as c:  # no tenant context: RLS hides every row
        assert c.execute(text("SELECT count(*) FROM acknowledgements")).scalar_one() == 0

    # through the API: a member of B, on B's path or on A's path, sees nothing
    b = member(other)
    b_path = url(other, f"decisions/{decided['decision']}/acknowledgement-links")
    for path in (b_path, links_url(decided)):
        assert client.get(path, headers=b).status_code == 404
        assert client.post(path, json={"driver_ids": ["D-03"]}, headers=b).status_code == 404
        assert client.delete(f"{path}/{link.link_id}", headers=b).status_code == 404
    listed = client.get(links_url(decided), headers=decided["cookies"]).json()
    assert [row["state"] for row in listed] == ["PENDING"]  # untouched
