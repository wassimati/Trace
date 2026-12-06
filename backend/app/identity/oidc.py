"""OpenID Connect relying party for the BFF (TEN-02): authorization code flow with PKCE.

1. /auth/login: random `state`, `nonce` and PKCE verifier go into a short-lived signed cookie
   (`trace_login`, HMAC-SHA256 with TRACE_SESSION_SECRET); the browser is sent to the
   provider's authorization endpoint (S256 challenge).
2. /auth/callback: the cookie must verify, be unexpired and carry the same `state`. The code
   is exchanged server-side (the client secret never reaches the browser). The ID token is
   verified against the provider's JWKS: signature (asymmetric algorithms only), `iss`, `aud`,
   `exp`/`iat`, and the `nonce` from step 1.
3. The user is provisioned from (iss, sub) and a server-side session is created.

The provider is discovered from its issuer (`/.well-known/openid-configuration`); its
`issuer` must equal the configured one exactly.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.identity.config import OidcSettings
from app.platform.errors import TraceDomainError, Unauthorized

LOGIN_COOKIE = "trace_login"
LOGIN_TTL_SECONDS = 600


class ProviderUnavailable(TraceDomainError):
    status, code = 503, "UNAVAILABLE"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


@dataclass(frozen=True)
class LoginState:
    state: str
    nonce: str
    verifier: str
    expires: int

    @property
    def challenge(self) -> str:
        return _b64(hashlib.sha256(self.verifier.encode()).digest())

    @staticmethod
    def new() -> LoginState:
        return LoginState(
            state=secrets.token_urlsafe(24),
            nonce=secrets.token_urlsafe(24),
            verifier=secrets.token_urlsafe(48),
            expires=int(time.time()) + LOGIN_TTL_SECONDS,
        )

    def seal(self, secret: str) -> str:
        body = _b64(json.dumps(self.__dict__, separators=(",", ":")).encode())
        mac = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
        return f"{body}.{mac}"

    @staticmethod
    def open(cookie: str | None, secret: str) -> LoginState:
        """The login state from its cookie; raises Unauthorized if missing, forged or expired."""
        if not cookie or "." not in cookie:
            raise Unauthorized("login state missing: start again from the login page")
        body, mac = cookie.rsplit(".", 1)
        expected = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(mac, expected):
            raise Unauthorized("login state rejected")
        try:
            state = LoginState(**json.loads(_unb64(body)))
        except (ValueError, TypeError):
            raise Unauthorized("login state rejected") from None
        if state.expires < time.time():
            raise Unauthorized("login took too long: start again")
        return state


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str
    display_name: str


class OidcClient:
    def __init__(self, settings: OidcSettings, http: httpx.Client | None = None) -> None:
        self.settings = settings
        self.http = http or httpx.Client(timeout=settings.trace_oidc_timeout_seconds)
        self._metadata: dict[str, Any] | None = None
        self._jwks: jwt.PyJWKSet | None = None

    # ------------------------------------------------------------------ provider metadata
    def _get(self, url: str) -> dict[str, Any]:
        try:
            response = self.http.get(url)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            raise ProviderUnavailable("the login provider is unreachable") from None

    def metadata(self) -> dict[str, Any]:
        if self._metadata is None:
            issuer = self.settings.trace_oidc_issuer.rstrip("/")
            meta = self._get(issuer + "/.well-known/openid-configuration")
            if meta.get("issuer", "").rstrip("/") != issuer:
                raise ProviderUnavailable(
                    "the login provider's issuer does not match the configuration"
                )
            self._metadata = meta
        return self._metadata

    def _keys(self, refresh: bool = False) -> jwt.PyJWKSet:
        if self._jwks is None or refresh:
            self._jwks = jwt.PyJWKSet.from_dict(self._get(self.metadata()["jwks_uri"]))
        return self._jwks

    # ------------------------------------------------------------------ flow
    def authorization_url(self, login: LoginState) -> str:
        query = {
            "response_type": "code",
            "client_id": self.settings.trace_oidc_client_id,
            "redirect_uri": self.settings.trace_oidc_redirect_uri,
            "scope": self.settings.trace_oidc_scopes,
            "state": login.state,
            "nonce": login.nonce,
            "code_challenge": login.challenge,
            "code_challenge_method": "S256",
        }
        return self.metadata()["authorization_endpoint"] + "?" + urlencode(query)

    def exchange(self, code: str, login: LoginState) -> Identity:
        """Code -> tokens -> a verified identity."""
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.settings.trace_oidc_redirect_uri,
            "client_id": self.settings.trace_oidc_client_id,
            "code_verifier": login.verifier,
        }
        secret = self.settings.trace_oidc_client_secret
        if secret is not None and secret.get_secret_value():  # empty = public client (PKCE only)
            data["client_secret"] = secret.get_secret_value()
        try:
            response = self.http.post(self.metadata()["token_endpoint"], data=data)
        except httpx.HTTPError:
            raise ProviderUnavailable("the login provider is unreachable") from None
        if response.status_code >= 400:
            raise Unauthorized("the login provider refused the sign-in")
        id_token = response.json().get("id_token") if response.content else None
        if not isinstance(id_token, str):
            raise Unauthorized("the login provider returned no ID token")
        return self.verify(id_token, login.nonce)

    def verify(self, id_token: str, nonce: str) -> Identity:
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError:
            raise Unauthorized("invalid ID token") from None
        if header.get("alg") not in self.settings.algorithms:
            raise Unauthorized("ID token algorithm not accepted")
        key = self._key(header.get("kid"))
        try:
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=self.settings.algorithms,
                audience=self.settings.trace_oidc_client_id,
                issuer=self.metadata()["issuer"],
                options={"require": ["iss", "sub", "aud", "exp", "iat"]},
                leeway=60,
            )
        except jwt.PyJWTError:
            raise Unauthorized("invalid ID token") from None
        if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
            raise Unauthorized("ID token nonce mismatch")
        name = claims.get("name") or claims.get("preferred_username") or claims.get("email") or ""
        return Identity(issuer=claims["iss"], subject=str(claims["sub"]), display_name=str(name))

    def _key(self, kid: str | None) -> jwt.PyJWK:
        for refresh in (False, True):  # a rotated key: refetch the JWKS once
            for key in self._keys(refresh).keys:
                if kid is None or key.key_id == kid:
                    return key
        raise Unauthorized("ID token signed with an unknown key")
