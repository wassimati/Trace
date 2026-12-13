"""/api/v2 identity and organizations (TEN-02, TEN-03; Aya 1).

Browser login routes (/auth/login, /auth/callback, /auth/logout) are BFF redirects, not part
of the JSON API contract, so they stay out of the OpenAPI document. /me, /orgs and
memberships follow the catalog.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.api.v2 import catalog
from app.api.v2.context import (
    SESSION_COOKIE,
    RequestContext,
    check_csrf,
    identity_for,
    platform_engine,
    requires,
)
from app.api.v2.jobs_api import _endpoint
from app.api.v2.jobs_api import _route_args as _base_route_args
from app.api.v2.schemas import (
    CreateOrganization,
    Me,
    MembershipUpsert,
    MembershipView,
    Organization,
    Page,
)
from app.config import Settings, get_settings
from app.identity.config import OidcSettings, get_oidc_settings
from app.identity.port import Principal
from app.platform.errors import CapabilityDisabled, TraceDomainError

SettingsDep = Annotated[Settings, Depends(get_settings)]


class PathMismatch(TraceDomainError):
    status, code = 422, "VALIDATION_ERROR"


EngineDep = Annotated[Any, Depends(platform_engine)]


def current_principal(request: Request, settings: SettingsDep, engine: EngineDep) -> Principal:
    """An authenticated caller for endpoints outside an organization (CSRF-checked on writes)."""
    del engine  # resolved first: 503 when the platform is off, before any identity check
    principal = identity_for(settings).authenticate(request.cookies.get(SESSION_COOKIE))
    check_csrf(request)
    return principal


PrincipalDep = Annotated[Principal, Depends(current_principal)]


@lru_cache(maxsize=1)
def _client(issuer: str, client_id: str):
    from app.identity.oidc import OidcClient

    return OidcClient(get_oidc_settings())


def _oidc() -> OidcSettings:
    oidc = get_oidc_settings()
    if not oidc.configured:
        raise CapabilityDisabled("login is not configured in this deployment (TRACE_OIDC_*)")
    return oidc


def _safe_path(path: str) -> str:
    return path if path.startswith("/") and not path.startswith("//") else "/"


def _route_args(e, extra: str) -> dict:
    """The shared route arguments; endpoints without a permission need only a signed-in user."""
    args = _base_route_args(e, extra)
    if e.permission is None:
        args["description"] = args["description"].replace(
            "Permission: `None`", "Permission: `none (signed-in user)`"
        )
    return args


def build_identity_router() -> APIRouter:
    router = APIRouter()

    # ------------------------------------------------------------------ browser login (BFF)
    @router.get("/auth/login", include_in_schema=False)
    def login(settings: SettingsDep) -> RedirectResponse:
        from app.identity.oidc import LOGIN_COOKIE, LOGIN_TTL_SECONDS, LoginState

        oidc = _oidc()
        state = LoginState.new()
        url = _client(oidc.trace_oidc_issuer, oidc.trace_oidc_client_id).authorization_url(state)
        response = RedirectResponse(url, status_code=302)
        response.set_cookie(
            LOGIN_COOKIE,
            state.seal(oidc.trace_session_secret.get_secret_value()),
            max_age=LOGIN_TTL_SECONDS,
            httponly=True,
            secure=True,
            samesite="lax",
            path="/api/v2/auth",
        )
        return response

    @router.get("/auth/callback", include_in_schema=False)
    def callback(
        request: Request,
        engine: EngineDep,
        code: Annotated[str, Query(min_length=1, max_length=2048)],
        state: Annotated[str, Query(min_length=1, max_length=200)],
    ) -> RedirectResponse:
        import hmac

        from app.identity.oidc import LOGIN_COOKIE, LoginState
        from app.platform.errors import Unauthorized
        from app.platform.identity_store import SessionStore, UserStore

        oidc = _oidc()
        login_state = LoginState.open(
            request.cookies.get(LOGIN_COOKIE), oidc.trace_session_secret.get_secret_value()
        )
        if not hmac.compare_digest(login_state.state, state):
            raise Unauthorized("login state mismatch")
        who = _client(oidc.trace_oidc_issuer, oidc.trace_oidc_client_id).exchange(code, login_state)
        user_id = UserStore(engine).provision(who.issuer, who.subject, who.display_name)
        token = SessionStore(engine).create(user_id, oidc.trace_user_session_hours)
        response = RedirectResponse(_safe_path(oidc.trace_oidc_post_login_path), status_code=302)
        response.delete_cookie(LOGIN_COOKIE, path="/api/v2/auth")
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(oidc.trace_user_session_hours * 3600),
            httponly=True,
            secure=True,
            samesite="lax",
            path="/",
        )
        return response

    @router.post("/auth/logout", include_in_schema=False, status_code=204)
    def logout(request: Request, engine: EngineDep) -> Response:
        from app.platform.identity_store import SessionStore

        check_csrf(request)
        token = request.cookies.get(SESSION_COOKIE)
        if token and get_oidc_settings().configured:
            SessionStore(engine).revoke(token)
        response = Response(status_code=204)
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    # ------------------------------------------------------------------ /me and organizations
    me = _endpoint("GET", "/me")

    @router.get(
        me.path,
        **_route_args(me, "The signed-in user and their memberships (401 without a session)."),
    )
    def get_me(principal: PrincipalDep, engine: EngineDep) -> Me:
        from app.platform.identity_store import OrgStore, UserStore

        memberships = [m for m, _ in OrgStore(engine).my_memberships(principal.user_id)]
        name = principal.display_name or UserStore(engine).display_name(principal.user_id)
        return Me(user_id=principal.user_id, display_name=name, memberships=memberships)

    orgs = _endpoint("GET", "/orgs")

    @router.get(
        orgs.path, **_route_args(orgs, "Organizations the caller is a member of, newest first.")
    )
    def list_orgs(principal: PrincipalDep, engine: EngineDep) -> Page[Organization]:
        from app.platform.identity_store import OrgStore

        return Page[Organization](
            items=[o for _, o in OrgStore(engine).my_memberships(principal.user_id)]
        )

    create = _endpoint("POST", "/orgs")

    @router.post(
        create.path,
        **_route_args(
            create,
            "Creates an organization; the caller becomes its member with every permission and "
            "the deployment's creator approval limit (none by default: may not approve). "
            "Requires the X-TRACE-CSRF: 1 header.",
        ),
    )
    def create_org(
        body: CreateOrganization, principal: PrincipalDep, engine: EngineDep, settings: SettingsDep
    ) -> Organization:
        from app.platform.identity_store import OrgStore

        return OrgStore(engine).create(
            principal.user_id,
            body.name,
            approval_limit_minor=settings.trace_org_creator_approval_limit_minor,
            currency=settings.trace_org_creator_approval_currency,
        )

    members = _endpoint("GET", catalog.ORG + "/memberships")

    @router.get(members.path, **_route_args(members, "Members of the organization."))
    def list_members(
        ctx: Annotated[RequestContext, Depends(requires("member:admin"))],
    ) -> Page[MembershipView]:
        from app.platform.identity_store import OrgStore

        return Page[MembershipView](items=OrgStore(ctx.engine).list_members(ctx.tenant_id))

    upsert = _endpoint("PUT", catalog.ORG + "/memberships/{user_id}")

    @router.put(
        upsert.path,
        **_route_args(
            upsert,
            "Creates or replaces a membership. 403 when it would grant a permission, a site or "
            "an approval limit the caller does not hold, when the caller targets themselves, or "
            "when the member holds a permission the caller lacks. 404 unknown user. 422 when the "
            "path and body user differ. Requires the X-TRACE-CSRF: 1 header.",
        ),
    )
    def upsert_member(
        user_id: str,
        body: MembershipUpsert,
        ctx: Annotated[RequestContext, Depends(requires("member:admin"))],
    ) -> MembershipView:
        from app.platform.identity_store import OrgStore

        if str(body.user_id) != user_id:
            raise PathMismatch("the path user and the body user differ")
        view, _created = OrgStore(ctx.engine).upsert(ctx.tenant, body)
        return view

    return router
