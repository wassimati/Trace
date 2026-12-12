"""TEN-02 / TEN-03 through the real app and PostgreSQL (RLS, app role): OIDC login with a fake
provider, BFF session, /me, logout, organizations and membership escalation rules."""

from __future__ import annotations

import os
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest

if not os.environ.get("TRACE_TEST_PG_ADMIN_URL"):
    pytest.skip("TRACE_TEST_PG_ADMIN_URL not set", allow_module_level=True)

from sqlalchemy import text

from app.api.v2 import identity_api
from app.domain.v2.tenancy import PERMISSIONS
from app.identity import config as oidc_config
from app.identity.oidc import OidcClient
from tests.identity.fake_oidc import CLIENT_ID, ISSUER, FakeProvider

CSRF = {"X-TRACE-CSRF": "1"}


@pytest.fixture()
def provider(monkeypatch):
    """Login configured against a fake OIDC provider."""
    fake = FakeProvider()
    for name, value in {
        "TRACE_OIDC_ISSUER": ISSUER,
        "TRACE_OIDC_CLIENT_ID": CLIENT_ID,
        "TRACE_OIDC_REDIRECT_URI": "https://testserver/api/v2/auth/callback",
        "TRACE_SESSION_SECRET": "t" * 40,
    }.items():
        monkeypatch.setenv(name, value)
    oidc_config.get_oidc_settings.cache_clear()
    identity_api._client.cache_clear()
    monkeypatch.setattr(
        identity_api,
        "_client",
        lambda *_: OidcClient(oidc_config.get_oidc_settings(), http=fake.client()),
    )
    yield fake
    oidc_config.get_oidc_settings.cache_clear()


@pytest.fixture()
def oidc_client(make_client, provider):
    """The app with the production identity (no dev cookies), over https: the login and
    session cookies are Secure, so a browser (and httpx) only sends them back over https."""
    client = make_client(trace_dev_auth=False)
    client.base_url = "https://testserver"
    return client


def sign_in(client, provider, *, subject="user-123") -> str:
    """Runs the browser flow; returns the session cookie value."""
    start = client.get("/api/v2/auth/login", follow_redirects=False)
    assert start.status_code == 302
    query = parse_qs(urlsplit(start.headers["location"]).query)
    provider.nonce = query["nonce"][0]
    provider.claims = {"sub": subject}
    done = client.get(
        "/api/v2/auth/callback",
        params={"code": "c-1", "state": query["state"][0]},
        follow_redirects=False,
    )
    assert done.status_code == 302, done.text
    assert done.headers["location"] == "/account"
    cookie = done.cookies.get("trace_session")
    assert cookie and cookie.startswith("s.")
    set_cookie = done.headers.get_list("set-cookie")
    session_header = next(h for h in set_cookie if h.startswith("trace_session="))
    for flag in ("HttpOnly", "Secure", "SameSite=lax"):
        assert flag.lower() in session_header.lower()
    return cookie


# ---------------------------------------------------------------- login (TEN-02)


def test_login_provisions_the_user_and_creates_a_session_stored_as_a_hash(
    oidc_client, provider, engines
):
    cookie = sign_in(oidc_client, provider)
    oidc_client.cookies.clear()
    me = oidc_client.get("/api/v2/me", headers={"Cookie": f"trace_session={cookie}"})
    assert me.status_code == 200, me.text
    assert me.json()["display_name"] == "Dana Dispatcher"
    assert me.json()["memberships"] == []
    _, migrator = engines
    with migrator.begin() as c:
        users = c.execute(text("SELECT oidc_issuer, oidc_subject FROM users")).all()
        hashes = [r.token_hash for r in c.execute(text("SELECT token_hash FROM user_sessions"))]
    assert [(u.oidc_issuer, u.oidc_subject) for u in users] == [(ISSUER, "user-123")]
    assert cookie not in hashes and len(hashes) == 1 and len(hashes[0]) == 64


def test_a_second_login_reuses_the_same_user(oidc_client, provider, engines):
    first = sign_in(oidc_client, provider)
    second = sign_in(oidc_client, provider)
    assert first != second
    _, migrator = engines
    with migrator.begin() as c:
        assert c.execute(text("SELECT count(*) FROM users")).scalar() == 1


def test_callback_without_the_login_cookie_or_with_another_state_is_refused(oidc_client, provider):
    assert (
        oidc_client.get("/api/v2/auth/callback", params={"code": "c", "state": "s"}).status_code
        == 401
    )
    oidc_client.get("/api/v2/auth/login", follow_redirects=False)
    wrong = oidc_client.get(
        "/api/v2/auth/callback", params={"code": "c", "state": "other"}, follow_redirects=False
    )
    assert wrong.status_code == 401


def test_logout_revokes_the_session(oidc_client, provider):
    cookie = sign_in(oidc_client, provider)
    oidc_client.cookies.clear()
    headers = {"Cookie": f"trace_session={cookie}"}
    assert (
        oidc_client.post("/api/v2/auth/logout", headers=headers).status_code == 403
    )  # no CSRF header
    assert oidc_client.post("/api/v2/auth/logout", headers={**headers, **CSRF}).status_code == 204
    assert oidc_client.get("/api/v2/me", headers=headers).status_code == 401


def test_no_session_forged_session_and_dev_cookies_are_refused_in_production_identity(
    oidc_client, provider
):
    assert oidc_client.get("/api/v2/me").status_code == 401
    assert (
        oidc_client.get("/api/v2/me", headers={"Cookie": "trace_session=s.forged"}).status_code
        == 401
    )
    dev = f"trace_session=dev.{uuid.uuid4()}"
    assert oidc_client.get("/api/v2/me", headers={"Cookie": dev}).status_code == 401


def test_without_login_configuration_authenticated_endpoints_answer_disabled(
    make_client, monkeypatch
):
    monkeypatch.delenv("TRACE_OIDC_ISSUER", raising=False)
    oidc_config.get_oidc_settings.cache_clear()
    client = make_client(trace_dev_auth=False)
    assert client.get("/api/v2/me").status_code == 503
    assert client.get("/api/v2/auth/login", follow_redirects=False).status_code == 503


# ---------------------------------------------------------------- organizations (TEN-03)


def test_a_signed_in_user_creates_an_organization_and_becomes_its_full_member(
    oidc_client, provider
):
    cookie = sign_in(oidc_client, provider)
    oidc_client.cookies.clear()
    headers = {"Cookie": f"trace_session={cookie}", **CSRF}
    created = oidc_client.post(
        "/api/v2/orgs", json={"name": "Semicolon Logistics"}, headers=headers
    )
    assert created.status_code == 201, created.text
    org = created.json()
    listed = oidc_client.get("/api/v2/orgs", headers=headers).json()["items"]
    assert [o["org_id"] for o in listed] == [org["org_id"]]
    me = oidc_client.get("/api/v2/me", headers=headers).json()
    assert me["memberships"][0]["org_id"] == org["org_id"]
    assert "member:admin" in me["memberships"][0]["permissions"]
    members = oidc_client.get(f"/api/v2/orgs/{org['org_id']}/memberships", headers=headers)
    assert members.status_code == 200 and len(members.json()["items"]) == 1
    # D-93: the member list names people as their login provider did (read-only field)
    assert members.json()["items"][0]["display_name"] == "Dana Dispatcher"


def creator_limit(client, provider, subject: str):
    cookie = sign_in(client, provider, subject=subject)
    client.cookies.clear()
    headers = {"Cookie": f"trace_session={cookie}", **CSRF}
    created = client.post("/api/v2/orgs", json={"name": "Limit Co"}, headers=headers)
    assert created.status_code == 201, created.text
    me = client.get("/api/v2/me", headers=headers).json()
    return me["memberships"][0].get("approval_limit")


def test_an_organization_creator_may_not_approve_unless_the_deployment_says_so(
    make_client, provider
):
    """Issue #40: default deny; option (b), an explicit deployment setting, grants a limit."""
    default = make_client(trace_dev_auth=False)
    default.base_url = "https://testserver"
    assert creator_limit(default, provider, "creator-default") is None

    explicit = make_client(
        trace_dev_auth=False,
        trace_org_creator_approval_limit_minor=250_000,
        trace_org_creator_approval_currency="EUR",
    )
    explicit.base_url = "https://testserver"
    assert creator_limit(explicit, provider, "creator-explicit") == {
        "amount_minor": 250_000,
        "currency": "EUR",
    }


def test_an_admin_without_an_approval_right_cannot_create_an_approver(
    client, member, tenants, engines
):
    """Issue #40 reproduction: an admin with every permission but no limit granted 100000."""
    a, _ = tenants
    admin = member(a, sorted(PERMISSIONS))  # every permission, approval_limit None
    target = member(a, ["network:read"])
    target_id = next(
        m["user_id"]
        for m in client.get(url_members(a), headers=admin).json()["items"]
        if m["permissions"] == ["network:read"]
    )
    grant = {
        "user_id": target_id,
        "permissions": ["decision:approve"],
        "approval_limit": {"amount_minor": 100_000, "currency": "EUR"},
    }
    r = client.put(f"{url_members(a)}/{target_id}", json=grant, headers={**admin, **CSRF})
    assert r.status_code == 403, r.text
    none = {**grant, "approval_limit": None}
    r = client.put(f"{url_members(a)}/{target_id}", json=none, headers={**admin, **CSRF})
    assert r.status_code == 200, r.text
    assert target  # the session of the member whose membership was changed


def url_members(tenant) -> str:
    return f"/api/v2/orgs/{tenant}/memberships"


def test_creating_an_organization_needs_the_csrf_header(client, member, tenants):
    headers = member(tenants[0])
    no_csrf = {"Cookie": headers["Cookie"]}
    assert client.post("/api/v2/orgs", json={"name": "X"}, headers=no_csrf).status_code == 403


def new_user(engines) -> uuid.UUID:
    _, migrator = engines
    user = uuid.uuid4()
    with migrator.begin() as c:
        c.execute(
            text("INSERT INTO users (id, oidc_issuer, oidc_subject) VALUES (:u, 'trace-dev', :s)"),
            {"u": user, "s": str(user)},
        )
    return user


def put_member(client, org, headers, user, permissions, **extra):
    body = {"user_id": str(user), "permissions": permissions, **extra}
    return client.put(f"/api/v2/orgs/{org}/memberships/{user}", json=body, headers=headers)


def test_an_admin_grants_and_updates_a_membership_and_it_is_audited(
    client, member, tenants, engines
):
    a, _ = tenants
    admin = member(a, ["member:admin", "network:read", "network:write"])
    user = new_user(engines)
    first = put_member(client, a, admin, user, ["network:read"])
    assert first.status_code == 200, first.text
    assert first.json()["permissions"] == ["network:read"]
    second = put_member(client, a, admin, user, ["network:read", "network:write"])
    assert second.json()["membership_id"] == first.json()["membership_id"]
    _, migrator = engines
    with migrator.begin() as c:
        actions = [
            r.action
            for r in c.execute(
                text("SELECT action FROM audit_log WHERE tenant_id = :t ORDER BY id"), {"t": a}
            )
        ]
    assert actions == ["membership.created", "membership.updated"]


def test_escalation_is_refused(client, member, tenants, engines):
    a, _ = tenants
    admin = member(
        a, ["member:admin", "network:read"], approval_limit_minor=5000, site_ids=["HUB-N"]
    )
    user = new_user(engines)
    lacks = put_member(
        client,
        a,
        admin,
        user,
        ["decision:approve"],
        site_ids=["HUB-N"],
        approval_limit={"amount_minor": 100, "currency": "EUR"},
    )
    assert lacks.status_code == 403 and lacks.json()["error"]["details"]["permissions"] == [
        "decision:approve"
    ]
    all_sites = put_member(
        client,
        a,
        admin,
        user,
        ["network:read"],
        approval_limit={"amount_minor": 100, "currency": "EUR"},
    )
    assert all_sites.status_code == 403
    above = put_member(
        client,
        a,
        admin,
        user,
        ["network:read"],
        site_ids=["HUB-N"],
        approval_limit={"amount_minor": 5001, "currency": "EUR"},
    )
    assert above.status_code == 403
    ok = put_member(
        client,
        a,
        admin,
        user,
        ["network:read"],
        site_ids=["HUB-N"],
        approval_limit={"amount_minor": 5000, "currency": "EUR"},
    )
    assert ok.status_code == 200


def test_an_admin_cannot_demote_a_stronger_member_or_edit_themselves(
    client, member, tenants, engines
):
    a, _ = tenants
    admin = member(a, ["member:admin", "network:read"])
    strong_user = new_user(engines)
    full = member(a, ["member:admin", "network:read", "decision:approve"])
    assert (
        put_member(client, a, full, strong_user, ["network:read", "decision:approve"]).status_code
        == 200
    )
    assert put_member(client, a, admin, strong_user, ["network:read"]).status_code == 403
    admin_id = admin["Cookie"].split("dev.")[1]
    assert (
        put_member(client, a, admin, admin_id, ["network:read", "member:admin"]).status_code == 403
    )


def test_an_admin_cannot_cut_back_a_member_with_wider_sites_or_a_higher_limit(
    client, member, tenants, engines
):
    """Same permissions, wider access: a site-limited admin, or one with a lower approval
    limit, must not demote that member (TEN-02 review M-1; app/identity/orgs.py)."""
    a, _ = tenants
    perms = ["member:admin", "network:read", "decision:approve"]
    full = member(a, perms, approval_limit_minor=900_000)
    site_admin = member(a, perms, site_ids=["HUB-N"], approval_limit_minor=900_000)
    low_admin = member(a, perms, approval_limit_minor=10_000)
    eur = lambda minor: {"amount_minor": minor, "currency": "EUR"}  # noqa: E731

    everywhere = new_user(engines)
    assert put_member(client, a, full, everywhere, ["network:read"]).status_code == 200
    # every site vs the caller's one site
    r = put_member(client, a, site_admin, everywhere, ["network:read"], site_ids=["HUB-N"])
    assert r.status_code == 403, r.text

    big = new_user(engines)
    ok = put_member(client, a, full, big, ["decision:approve"], approval_limit=eur(500_000))
    assert ok.status_code == 200, ok.text
    # 5,000 EUR may approve more than the caller's 100 EUR: no cutting it back
    r = put_member(client, a, low_admin, big, ["decision:approve"], approval_limit=eur(5_000))
    assert r.status_code == 403, r.text
    # an admin whose own scope covers the member may still edit them
    r = put_member(client, a, full, big, ["decision:approve"], approval_limit=eur(5_000))
    assert r.status_code == 200, r.text


def test_unknown_user_and_path_body_mismatch(client, member, tenants, engines):
    a, _ = tenants
    admin = member(a, ["member:admin", "network:read"])
    assert put_member(client, a, admin, uuid.uuid4(), ["network:read"]).status_code == 404
    user = new_user(engines)
    body = {"user_id": str(uuid.uuid4()), "permissions": ["network:read"]}
    assert (
        client.put(f"/api/v2/orgs/{a}/memberships/{user}", json=body, headers=admin).status_code
        == 422
    )


def test_another_organizations_memberships_are_not_found_and_need_member_admin(
    client, member, tenants, engines
):
    a, b = tenants
    admin_a = member(a, ["member:admin", "network:read"])
    member(b, ["member:admin"])
    assert client.get(f"/api/v2/orgs/{b}/memberships", headers=admin_a).status_code == 404
    assert put_member(client, b, admin_a, new_user(engines), ["network:read"]).status_code == 404
    reader = member(a, ["network:read"])
    assert client.get(f"/api/v2/orgs/{a}/memberships", headers=reader).status_code == 403


def test_orgs_lists_only_the_callers_organizations(client, member, tenants):
    a, b = tenants
    headers = member(a, ["network:read"])
    member(b, ["network:read"])
    items = client.get("/api/v2/orgs", headers=headers).json()["items"]
    assert [i["org_id"] for i in items] == [str(a)]
