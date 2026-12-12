"""TEN-02 unit tests: login state cookie, ID token verification, grant rules. No database."""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from pydantic import SecretStr

from app.api.v2.schemas import MembershipUpsert
from app.domain.v2.common import Money
from app.domain.v2.tenancy import TenantContext
from app.identity.config import OidcSettings
from app.identity.oidc import LoginState, OidcClient, ProviderUnavailable
from app.identity.orgs import check_grant
from app.platform.errors import Forbidden, Unauthorized
from tests.identity.fake_oidc import CLIENT_ID, ISSUER, FakeProvider

SECRET = "s" * 40


def settings(**overrides) -> OidcSettings:
    values = {
        "trace_oidc_issuer": ISSUER,
        "trace_oidc_client_id": CLIENT_ID,
        "trace_oidc_redirect_uri": "https://app.test/api/v2/auth/callback",
        "trace_session_secret": SecretStr(SECRET),
        **overrides,
    }
    return OidcSettings(_env_file=None, **values)


# ---------------------------------------------------------------- configuration


def test_login_is_configured_only_with_issuer_client_redirect_and_a_long_secret():
    assert settings().configured
    assert not settings(trace_oidc_issuer="").configured
    assert not settings(trace_session_secret=SecretStr("short")).configured
    assert not OidcSettings(_env_file=None).configured


def test_only_asymmetric_algorithms_are_accepted():
    assert settings(trace_oidc_algorithms="RS256,none,HS256,ES256").algorithms == ["RS256", "ES256"]


# ---------------------------------------------------------------- login state cookie


def test_login_state_round_trips_and_carries_an_s256_challenge():
    state = LoginState.new()
    opened = LoginState.open(state.seal(SECRET), SECRET)
    assert opened == state
    assert len(state.challenge) == 43 and "=" not in state.challenge


@pytest.mark.parametrize("cookie", [None, "", "nodot", "abc.def"])
def test_missing_or_forged_login_state_is_refused(cookie):
    with pytest.raises(Unauthorized):
        LoginState.open(cookie, SECRET)


def test_login_state_signed_with_another_secret_or_expired_is_refused():
    state = LoginState.new()
    with pytest.raises(Unauthorized):
        LoginState.open(state.seal("x" * 40), SECRET)
    old = LoginState(state.state, state.nonce, state.verifier, int(time.time()) - 1)
    with pytest.raises(Unauthorized, match="too long"):
        LoginState.open(old.seal(SECRET), SECRET)


def test_a_tampered_login_state_body_is_refused():
    _body, mac = LoginState.new().seal(SECRET).rsplit(".", 1)
    other_body, _ = LoginState.new().seal(SECRET).rsplit(".", 1)
    with pytest.raises(Unauthorized):
        LoginState.open(f"{other_body}.{mac}", SECRET)


# ---------------------------------------------------------------- ID token verification


@pytest.fixture()
def provider():
    p = FakeProvider()
    p.nonce = "n-1"
    return p


def client(provider: FakeProvider, **overrides) -> OidcClient:
    return OidcClient(settings(**overrides), http=provider.client())


def test_authorization_url_uses_pkce_state_nonce_and_the_configured_client(provider):
    state = LoginState.new()
    url = client(provider).authorization_url(state)
    assert url.startswith(ISSUER + "/auth?")
    for part in (
        "response_type=code",
        f"client_id={CLIENT_ID}",
        f"state={state.state}",
        f"nonce={state.nonce}",
        f"code_challenge={state.challenge}",
        "code_challenge_method=S256",
    ):
        assert part in url


def test_a_valid_id_token_gives_the_provider_identity(provider):
    who = client(provider).verify(provider.id_token(), "n-1")
    assert (who.issuer, who.subject, who.display_name) == (ISSUER, "user-123", "Dana Dispatcher")


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "someone-else"},
        {"iss": "https://evil.example"},
        {"nonce": "n-2"},
        {"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200},
    ],
    ids=["audience", "issuer", "nonce", "expired"],
)
def test_id_tokens_for_another_client_issuer_nonce_or_time_are_refused(provider, claims):
    with pytest.raises(Unauthorized):
        client(provider).verify(provider.id_token(**claims), "n-1")


def test_unsigned_and_hmac_tokens_are_refused(provider):
    now = int(time.time())
    body = {
        "iss": ISSUER,
        "sub": "x",
        "aud": CLIENT_ID,
        "iat": now,
        "exp": now + 60,
        "nonce": "n-1",
    }
    with pytest.raises(Unauthorized, match="algorithm"):
        client(provider).verify(jwt.encode(body, None, algorithm="none"), "n-1")
    with pytest.raises(Unauthorized, match="algorithm"):
        client(provider).verify(jwt.encode(body, "k" * 32, algorithm="HS256"), "n-1")


def test_a_token_signed_by_another_key_is_refused(provider):
    impostor = FakeProvider()
    impostor.nonce = "n-1"
    with pytest.raises(Unauthorized):
        client(provider).verify(impostor.id_token(), "n-1")


def test_the_discovered_issuer_must_match_the_configuration(provider):
    provider.discovery_issuer = "https://other.example"
    with pytest.raises(ProviderUnavailable):
        client(provider).metadata()


def test_code_exchange_sends_the_pkce_verifier_and_verifies_the_returned_token(provider):
    state = LoginState.new()
    provider.nonce = state.nonce
    who = client(provider, trace_oidc_client_secret=SecretStr("cs")).exchange("code-1", state)
    assert who.subject == "user-123"
    sent = provider.token_requests[-1]
    assert sent["code"] == ["code-1"] and sent["code_verifier"] == [state.verifier]
    assert sent["client_secret"] == ["cs"]


def test_an_empty_client_secret_means_a_public_client(provider):
    state = LoginState.new()
    provider.nonce = state.nonce
    client(provider, trace_oidc_client_secret=SecretStr("")).exchange("code-1", state)
    assert "client_secret" not in provider.token_requests[-1]


def test_a_refused_code_is_unauthorized(provider):
    provider.token_status = 400
    with pytest.raises(Unauthorized):
        client(provider).exchange("bad", LoginState.new())


# ---------------------------------------------------------------- grant rules (TEN-03)


def ctx(**overrides) -> TenantContext:
    values = {
        "tenant_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
        "membership_id": uuid.uuid4(),
        "permissions": frozenset({"member:admin", "network:read", "network:write"}),
        "correlation_id": "c-test",
        **overrides,
    }
    return TenantContext(**values)


def upsert(**overrides) -> MembershipUpsert:
    return MembershipUpsert(
        **{"user_id": uuid.uuid4(), "permissions": ["network:read"], **overrides}
    )


def test_an_admin_can_grant_what_they_hold():
    check_grant(ctx(), upsert(permissions=["network:read", "network:write"]))


def test_an_admin_cannot_grant_a_permission_they_lack():
    with pytest.raises(Forbidden) as err:
        check_grant(ctx(), upsert(permissions=["network:read", "decision:approve"]))
    assert err.value.details == {"permissions": ["decision:approve"]}


def test_an_admin_cannot_change_their_own_membership():
    caller = ctx()
    with pytest.raises(Forbidden, match="own membership"):
        check_grant(caller, upsert(user_id=caller.user_id))


def test_a_site_scoped_admin_can_only_grant_their_own_sites():
    caller = ctx(site_ids=frozenset({"HUB-N"}))
    check_grant(caller, upsert(site_ids=["HUB-N"]))
    with pytest.raises(Forbidden):
        check_grant(caller, upsert(site_ids=None))
    with pytest.raises(Forbidden):
        check_grant(caller, upsert(site_ids=["HUB-N", "HUB-S"]))


def test_an_admin_with_an_approval_limit_can_grant_at_most_their_own():
    """Issue #40 acceptance: None means "may not approve" (frozen contract), the smallest grant."""
    caller = ctx(approval_limit=Money(amount_minor=100_000, currency="EUR"))
    check_grant(caller, upsert(approval_limit=Money(amount_minor=100_000, currency="EUR")))
    check_grant(caller, upsert(approval_limit=None))
    for limit in (
        Money(amount_minor=100_001, currency="EUR"),
        Money(amount_minor=1_000, currency="USD"),
    ):
        with pytest.raises(Forbidden, match="above your own"):
            check_grant(caller, upsert(approval_limit=limit))


def test_an_admin_without_an_approval_right_cannot_grant_one():
    """Issue #40: no limit is not "no cap"; an admin who may not approve cannot create approvers."""
    caller = ctx()
    assert caller.approval_limit is None and not caller.may_approve(
        Money(amount_minor=0, currency="EUR")
    )
    check_grant(caller, upsert(approval_limit=None))
    for amount in (1, 100_000, 10**12):
        with pytest.raises(Forbidden, match="do not hold"):
            check_grant(caller, upsert(approval_limit=Money(amount_minor=amount, currency="EUR")))


def test_the_creator_limit_setting_is_validated_and_absent_by_default():
    from pydantic import ValidationError

    from app.config import Settings

    assert Settings(_env_file=None).trace_org_creator_approval_limit_minor is None  # default deny
    assert (
        Settings(
            _env_file=None, trace_org_creator_approval_limit_minor=500_000
        ).trace_org_creator_approval_limit_minor
        == 500_000
    )
    for bad in (
        {"trace_org_creator_approval_limit_minor": -1},
        {"trace_org_creator_approval_currency": "eur"},
        {"trace_org_creator_approval_currency": "EURO"},
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **bad)
