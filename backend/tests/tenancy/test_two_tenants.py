"""RES-06 (Aya 2): tenant B never sees or changes tenant A's data, through any v2 route.

docs/architecture/security-tenancy.md: "every route called as tenant A with tenant B's ids
answers 404, for reads and writes"; SSE streams re-check membership; RLS is the last line.

Two tenants with identical demo networks. Tenant A also has an import, an incident, a
succeeded analysis (job, scenarios), an approved decision and a membership. Then every
implemented org-scoped route of the v2 catalog is called as a member of B (with every
permission):

1. under A's org id with A's ids          -> 404 (not a member of A);
2. under B's own org id with A's ids      -> 404 for path ids; body ids refused (4xx);
3. B's lists                              -> contain none of A's objects.

No response may contain A's private markers, A's state must be unchanged afterwards, and
inside B's tenant context PostgreSQL returns no row of A. A coverage test fails when a new
org-scoped route is implemented without a case here.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from typing import Any

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

from sqlalchemy import text

from app.api.v2.catalog import ENDPOINTS, IMPLEMENTED, ORG
from app.domain.v2.tenancy import PERMISSIONS
from app.platform.snapshot_store import SnapshotStore
from tests.platform.test_analyses import activate, analyse, demo_doc, draft, report, work

# Every permission of the frozen catalogue, so routes added later (e.g. PLT-09's
# integration:admin) are covered without editing this list.
EVERYTHING = sorted(PERMISSIONS)
DRIVER = demo_doc()["drivers"][0]["id"]  # a driver of the demo network (both tenants)
SECRET = "ALPHA-ONLY network name"  # appears only in tenant A's snapshot
SITE_SECRET = "ALPHA-ONLY site name"  # a site renamed by A's import: in A's network records only


# ------------------------------------------------------------------ tenant A's world


@dataclass
class TenantA:
    org: uuid.UUID
    cookies: dict[str, str]
    user_id: str
    snapshot_uuid: str
    snapshot_hash: str
    incident_uuid: str
    import_id: str
    analysis_id: str
    scenario_id: str
    plan_id: str
    job_id: str
    decision_id: str
    robustness_id: str = ""
    n1_scan_id: str = ""  # behind GET /vulnerabilities (RES-06 review)
    envelope_id: str = ""  # behind GET /safety-envelope (RES-06 review)
    link_id: str = ""
    ack_token: str = ""  # shown once to A; must never reach B
    objective: dict[str, Any] = field(default_factory=dict)
    alt_plan_id: str = ""  # a feasible plan other than the recommendation (why-not)

    def ids(self) -> dict[str, str]:
        return {
            "org_id": str(self.org),
            "entity": "vehicles",
            "record_id": "T-07",
            "user_id": self.user_id,
            "import_id": self.import_id,
            "snapshot_uuid": self.snapshot_uuid,
            "job_id": self.job_id,
            "analysis_id": self.analysis_id,
            "scenario_id": self.scenario_id,
            "decision_id": self.decision_id,
            "link_id": self.link_id,
            "plan_id": self.plan_id,
        }

    def markers(self) -> set[str]:
        """Values only tenant A's data contains (B's world is otherwise identical)."""
        return {
            SECRET,
            self.decision_id,
            self.incident_uuid,
            self.analysis_id,
            self.robustness_id,
            self.n1_scan_id,
            self.envelope_id,
            self.snapshot_uuid,
            self.snapshot_hash,  # A's network differs from B's (name), so does its hash
            SITE_SECRET,
            self.import_id,
            self.link_id,
            self.ack_token,
        }


def url(org, *rest: str) -> str:
    return "/api/v2/orgs/" + "/".join([str(org), *rest])


@pytest.fixture()
def world(client, engines, tenants, member):
    a, b = tenants
    cookies = member(a, EVERYTHING, approval_limit_minor=1_000_000)
    user_id = cookies["Cookie"].split("dev.", 1)[1]

    doc = {**demo_doc(), "name": SECRET}
    digest = activate(engines, a, doc)
    snapshot_uuid = str(SnapshotStore(engines[0]).active(a).snapshot_uuid)

    inc = report(client, a, cookies, draft(doc), key="iso-inc-0001")
    assert inc.status_code == 201, inc.text
    incident_uuid = inc.json()["incident_uuid"]
    made = analyse(client, a, cookies, incident_uuid, digest, "iso-an-0001")
    assert made.status_code == 202, made.text
    assert work(engines) == [True]
    view = client.get(url(a, "analyses", made.json()["analysis_id"]), headers=cookies).json()
    best = next(s for s in view["scenarios"] if s["plan_id"] == view["recommended_plan_id"])
    alt = next(s for s in view["scenarios"] if s["feasible"] and s is not best)

    # The report analyses (RES-02 / RES-04) behind GET /vulnerabilities and /robustness.
    reports = {}
    for kind, inc_id in (("n1_scan", None), ("robustness", incident_uuid)):
        body = {"kind": kind, "snapshot_hash": digest, "idempotency_key": f"iso-{kind}"}
        if inc_id:
            body["incident_uuid"] = inc_id
        r = client.post(url(a, "analyses"), json=body, headers=cookies)
        assert r.status_code == 202, r.text
        assert work(engines) == [True]
        reports[kind] = r.json()["analysis_id"]
    # The safety envelope (RES-03, D-89) of tenant A's recommended plan.
    r = client.post(
        url(a, "analyses"),
        json={
            "kind": "safety_envelope",
            "incident_uuid": incident_uuid,
            "snapshot_hash": digest,
            "idempotency_key": "iso-safety-envelope",
            "plan": {"analysis_id": view["analysis_id"], "plan_id": best["plan_id"]},
        },
        headers=cookies,
    )
    assert r.status_code == 202, r.text
    assert work(engines) == [True]
    reports["safety_envelope"] = r.json()["analysis_id"]

    approved = client.post(
        url(a, "decisions"),
        json={
            "analysis_id": view["analysis_id"],
            "plan_id": best["plan_id"],
            "base_snapshot_hash": digest,
            "expected_objective": best["metrics"]["objective"],
            "comment": "approved by tenant A",
            "idempotency_key": "iso-dec-0001",
        },
        headers=cookies,
    )
    assert approved.status_code == 201, approved.text

    # A driver receipt link of the approved decision (TEN-08, Aya 1): its id and its token
    # (shown once, to A) are markers that must never reach B.
    issued = client.post(
        url(a, "decisions", approved.json()["decision_id"], "acknowledgement-links"),
        json={"driver_ids": [DRIVER], "hours": 24},
        headers=cookies,
    )
    assert issued.status_code == 201, issued.text
    link = issued.json()["links"][0]

    # An import last: it writes network records, which would make the snapshot above stale.
    up = client.post(
        url(a, "imports"),
        content=demo_doc_bytes(),
        headers={**cookies, "Content-Type": "application/json"},
    )
    assert up.status_code == 202, up.text
    work(engines)

    # Tenant B: the same demo network (same entity ids, e.g. T-07), its own snapshot.
    activate(engines, b, demo_doc())
    return TenantA(
        org=a,
        cookies=cookies,
        user_id=user_id,
        snapshot_uuid=snapshot_uuid,
        snapshot_hash=digest,
        incident_uuid=incident_uuid,
        import_id=up.json()["import_id"],
        analysis_id=view["analysis_id"],
        scenario_id=best["scenario_id"],
        plan_id=best["plan_id"],
        job_id=view["job"]["job_id"],
        decision_id=approved.json()["decision_id"],
        robustness_id=reports["robustness"],
        n1_scan_id=reports["n1_scan"],
        envelope_id=reports["safety_envelope"],
        link_id=link["link_id"],
        ack_token=link["token"],
        objective=best["metrics"]["objective"],
        alt_plan_id=alt["plan_id"],
    )


def demo_doc_bytes() -> bytes:
    """A's import: the demo network with one site renamed, so A's network records carry a
    value B's never do (RES-06 review: the network lists had no marker of their own)."""
    import json

    doc = demo_doc()
    doc["sites"][0] = {**doc["sites"][0], "name": SITE_SECRET}
    return json.dumps(doc).encode()


# ------------------------------------------------------------------ requests per route


def body_for(method: str, path: str, a: TenantA) -> tuple[dict | None, bytes | None]:
    """A request body that would succeed for tenant A (so a refusal is about the tenant)."""
    vehicle = next(v for v in demo_doc()["vehicles"] if v["id"] == "T-07")
    bodies: dict[tuple[str, str], Any] = {
        ("PUT", "/memberships/{user_id}"): {
            "user_id": a.user_id,
            "permissions": ["network:read"],
            "approval_limit": {"amount_minor": 1000, "currency": "EUR"},
        },
        ("POST", "/network/{entity}"): {
            "id": "T-99",
            "entity": "vehicles",
            "data": {**vehicle, "id": "T-99"},
            "version": 1,
        },
        ("PUT", "/network/{entity}/{record_id}"): {
            "id": "T-07",
            "entity": "vehicles",
            "data": {**vehicle, "site_id": "HUB-S"},
            "version": 1,
        },
        ("POST", "/snapshots:validate"): demo_doc(),
        ("POST", "/snapshots"): {"idempotency_key": "iso-snap-0001"},
        ("POST", "/incidents"): draft(demo_doc()),
        ("POST", "/jobs"): {"kind": "smoke.echo", "idempotency_key": "iso-job-0001"},
        ("POST", "/analyses"): {
            "kind": "recover",
            "incident_uuid": a.incident_uuid,
            "snapshot_hash": a.snapshot_hash,
            "idempotency_key": "iso-an-0002",
        },
        ("POST", "/decisions"): {
            "analysis_id": a.analysis_id,
            "plan_id": a.plan_id,
            "base_snapshot_hash": a.snapshot_hash,
            "expected_objective": a.objective,
            "comment": "tenant B tries",
            "idempotency_key": "iso-dec-0002",
        },
        ("POST", "/decisions/{decision_id}/acknowledgement-links"): {
            "driver_ids": [DRIVER],
            "hours": 24,
        },
        # AI and explanation routes (AI-10/11/12/14)
        ("POST", "/incidents:intake"): {
            "text": "Truck T-07 broke down at 08:20, repair about 90 minutes",
            "snapshot_id": demo_doc()["snapshot_id"],
        },
        ("POST", "/analyses/{analysis_id}/my-plan"): {
            "id": "P-OPERATOR-iso",
            "source": "OPERATOR",
            "actions": [{"type": "HOLD_DEPARTURE", "leg_id": "L-12", "minutes": 15}],
        },
        ("POST", "/copilot/messages"): {
            "analysis_id": a.analysis_id,
            "text": "What if the repair takes 30 minutes?",
        },
    }
    if (method, path) == ("POST", "/imports"):
        return None, demo_doc_bytes()
    return bodies.get((method, path)), None


ORG_ROUTES = [e for e in ENDPOINTS if e.status == IMPLEMENTED and e.path.startswith(ORG)]
LISTS = {
    "/memberships",
    "/network/{entity}",
    "/snapshots",
    "/incidents",
    "/decisions",
    "/vulnerabilities",  # the org's latest report: B's must never be A's
    "/safety-envelope",
}
PATH_IDS = {
    "user_id",
    "record_id",
    "import_id",
    "snapshot_uuid",
    "job_id",
    "analysis_id",
    "decision_id",
    "link_id",
    "plan_id",
}


# Routes with a required query parameter. MA is the synthetic fixture (PLT-09, D-72): the only
# country that answers 200 without a provider refresh, so the control below stays meaningful.
QUERY = {"/fuel-prices": {"country": "MA"}}


def call(client, method, path, org, a: TenantA, headers, *, extra=None):
    ids = {**a.ids(), "org_id": str(org)}
    params = QUERY.get(path.removeprefix(ORG))
    if path.endswith("/robustness"):
        ids["analysis_id"] = a.robustness_id
    if path.endswith("/why-not/{plan_id}"):  # the recommendation itself is 422 SAME_PLAN
        ids["plan_id"] = a.alt_plan_id
    target = "/api/v2" + path.replace("{org_id}", ids["org_id"]).format(**ids)
    json_body, raw = body_for(method, path.removeprefix(ORG), a)
    h = {**headers, **(extra or {})}
    if method == "PUT" and "/network/" in path:
        h["If-Match"] = "1"
    if raw is not None:
        h["Content-Type"] = "application/json"
        return client.request(method, target, content=raw, headers=h, params=params)
    return client.request(method, target, json=json_body, headers=h, params=params)


def leaks(response, a: TenantA, sent: str) -> set[str]:
    """A's private values in a response, other than the ones the caller sent itself."""
    return {m for m in a.markers() if m in response.text and m not in sent}


def a_state(client, a: TenantA) -> dict:
    get = lambda *p: client.get(url(a.org, *p), headers=a.cookies).json()  # noqa: E731
    return {
        "vehicle": get("network", "vehicles", "T-07"),
        "vehicles": sorted(r["id"] for r in get("network", "vehicles")["items"]),
        "memberships": get("memberships"),
        "decisions": [d["decision_id"] for d in get("decisions")["items"]],
        "incidents": [i["incident_uuid"] for i in get("incidents")["items"]],
        "job": get("jobs", a.job_id)["status"],
        "snapshots": [s["snapshot_uuid"] for s in get("snapshots")["items"]],
    }


# ------------------------------------------------------------------ the tests


def test_every_org_route_has_a_negative_case():
    """A newly implemented org-scoped route must be added here (body and ids)."""
    known_params = {"org_id", "entity", *PATH_IDS, "scenario_id"}
    for e in ORG_ROUTES:
        assert set(e.path_params) <= known_params, f"{e.method} {e.path}: unknown path id"
        sub = e.path.removeprefix(ORG)
        if e.method in ("POST", "PUT") and not sub.endswith(("/activate", "/cancel")):
            assert body_for(e.method, sub, _dummy())[0] is not None or (
                e.method,
                sub,
            ) == ("POST", "/imports"), f"{e.method} {e.path}: no request body in body_for"


def _dummy() -> TenantA:
    z = str(uuid.UUID(int=0))
    return TenantA(uuid.UUID(int=0), {}, z, z, "sha256:" + "0" * 64, z, z, z, "S", "P", z, z)


def test_tenant_b_never_reaches_tenant_a(client, world, member, tenants):
    a = world
    _, b = tenants
    attacker = member(b, EVERYTHING, approval_limit_minor=1_000_000)
    before = a_state(client, a)
    problems: list[str] = []

    # Control: the very same reads succeed for A, so a 404 below is about the tenant,
    # not a malformed URL.
    for e in ORG_ROUTES:
        if e.method == "GET" and not e.path.endswith("/events"):
            r = call(client, e.method, e.path, a.org, a, a.cookies)
            assert r.status_code == 200, f"control {e.method} {e.path}: {r.status_code} {r.text}"

    # RES-06 review: the markers of the "latest"/list reads must really be in A's own answers
    # (else the negative checks below prove nothing), and never in B's. Checked before B's
    # attempts: one of them (PUT /memberships/{A's user} under B) legitimately makes A's user,
    # a global identity, a member of B, so the user id is not a marker after that.
    own = {
        ("network", "sites"): SITE_SECRET,
        ("vulnerabilities",): a.snapshot_hash,  # the report carries its snapshot, not its id
        ("memberships",): a.user_id,
        ("snapshots",): a.snapshot_uuid,
    }
    for path, marker in own.items():
        mine = client.get(url(a.org, *path), headers=a.cookies)
        assert mine.status_code == 200 and marker in mine.text, f"control {path}: no marker"
        theirs = client.get(url(b, *path), headers=attacker)
        if marker in theirs.text:
            problems.append(f"GET {'/'.join(path)} under B's org shows A's {marker}")
    envelope = call(client, "GET", ORG + "/safety-envelope", a.org, a, a.cookies)
    assert envelope.status_code == 200 and a.snapshot_hash in envelope.text, "control envelope"

    for e in ORG_ROUTES:
        sub = e.path.removeprefix(ORG)
        label = f"{e.method} {e.path}"

        # 1. A's org id, A's ids, B's identity: not a member of A -> 404.
        r = call(client, e.method, e.path, a.org, a, attacker)
        if r.status_code != 404:
            problems.append(f"{label} as B under A's org: {r.status_code} (expected 404)")
        if found := leaks(r, a, r.request.url.path + (r.request.content or b"").decode()):
            problems.append(f"{label} under A's org leaked {sorted(found)}")

        # 2. B's own org id with A's ids.
        r = call(client, e.method, e.path, b, a, attacker)
        sent = r.request.url.path + (r.request.content or b"").decode()
        if set(e.path_params) & PATH_IDS:
            # B's own objects: B has its own T-07, and a membership in B is B's to grant
            # (user ids are global identities). Those must still leak nothing of A.
            own = sub in ("/network/{entity}/{record_id}", "/memberships/{user_id}")
            if not own and r.status_code != 404:
                problems.append(
                    f"{label} with A's ids under B's org: {r.status_code} {r.text[:200]}"
                )
        elif (
            e.method == "POST"
            and sub in ("/analyses", "/decisions", "/copilot/messages")
            and r.status_code < 400
        ):
            problems.append(f"{label} with A's ids in the body under B's org: {r.status_code}")
        if found := leaks(r, a, sent):
            problems.append(f"{label} under B's org leaked {sorted(found)}")
        listed = e.method == "GET" and sub in LISTS and r.status_code == 200
        if listed and (found := {m for m in a.markers() if m in r.text}):
            problems.append(f"{label}: B's list shows A's {sorted(found)}")

    # SSE: the job stream of A is not opened for B, under either org id.
    for org in (a.org, b):
        r = client.get(
            url(org, "jobs", a.job_id, "events"),
            headers={**attacker, "Accept": "text/event-stream"},
        )
        if r.status_code != 404:
            problems.append(f"SSE jobs/{{A}}/events under {org}: {r.status_code}")

    # Organization listing and /me show only B.
    orgs = client.get("/api/v2/orgs", headers=attacker)
    if str(a.org) in orgs.text:
        problems.append("GET /orgs lists tenant A to B")
    if str(a.org) in client.get("/api/v2/me", headers=attacker).text:
        problems.append("GET /me shows tenant A to B")

    assert problems == []
    assert a_state(client, a) == before, "tenant A's data changed after B's attempts"


def test_rls_hides_every_row_of_a_inside_b(world, engines, tenants):
    """Last line of defence: as the app role in B's tenant context, no tenant table shows A."""
    a, b = tenants
    app_engine, migrator = engines
    with migrator.connect() as c:
        tables = [
            r.relname
            for r in c.execute(
                text(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                    " AND n.nspname = 'public' WHERE c.relkind = 'r' AND EXISTS (SELECT 1 FROM"
                    " pg_attribute x WHERE x.attrelid = c.oid AND x.attname = 'tenant_id'"
                    " AND NOT x.attisdropped)"
                )
            )
        ]
        owned = {
            t: c.execute(text(f"SELECT count(*) FROM {t} WHERE tenant_id = :a"), {"a": a}).scalar()
            for t in tables
        }
    assert sum(owned.values()) > 0, "tenant A has data (otherwise this test proves nothing)"
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(b)})
        visible = {
            t: c.execute(text(f"SELECT count(*) FROM {t} WHERE tenant_id = :a"), {"a": a}).scalar()
            for t in tables
        }
    assert {t: n for t, n in visible.items() if n} == {}
