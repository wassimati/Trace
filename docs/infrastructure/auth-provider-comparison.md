# Staging login provider: Zitadel Cloud Free vs Auth0 Free (TEN-02)

Prepared 2026-12-12 from the providers' public pages only: **no account was created, nothing
was provisioned or paid**. ✔ = confirmed in a cited source, ✖ = not met, ? = not verified or
sources disagree. Discovery values come from stand-in instances (zitadel.cloud,
samples.auth0.com): the real instance must be re-checked after signup. The decision is
Aya 1's (TEN-02 owner).

Requirements are those of `backend/app/identity/oidc.py` (runbook §3) plus the project rules:
free with no billing, EU data residency for staging, manual synthetic users only.

| # | Requirement | Zitadel Cloud Free | Auth0 Free |
|---|---|---|---|
| 1 | Free, no credit card, no add-on | ✔ US$0, "Start for free" [Z1]. **? No card at signup is unverified:** the pricing detail table lists "Payment method: Credit Card" for every tier [Z2]. | ✔ $0. "No credit card needed to sign up". A card check applies only to custom domains [A1]. |
| 2a | EU data residency | ✔ Region is chosen when the instance is created: EU = GCP europe-west3 (Frankfurt). US, CH and AU are also offered [Z3]. Pricing lists "EU, US, Switzerland, Australia" with no plan restriction [Z1]. Caveats from the DPA: support and engineering access, notifications and transit are not region-pinned [Z4]. | ✔ EU region (sub-localities EU, EU-2), domain `<tenant>.eu.auth0.com` [A2]. **? EU on the Free plan:** only community posts confirm it [A3]. The Free plan allows one tenant, and the region cannot be changed later (community) [A3]. |
| 2b | DPA / GDPR terms on free | ✔ (mostly) The DPA "is part of the Agreement" and binds on entering it. Its sub-processor table lists the Free plan [Z4]. | ? The Okta/Auth0 DPA is published on Okta Trust & Compliance [A4]. **Whether it applies to Free accounts is unverified.** |
| 3 | Auth code + PKCE S256 in discovery | ✔ `code_challenge_methods_supported: ["S256"]` (live discovery of zitadel.cloud) [Z5] | ✔ `["S256","plain"]` (live discovery of samples.auth0.com) [A5] |
| 4 | ID token RS256/ES256, aud = client id, nonce | ✔ RS256 by default. ES256, EdDSA and others are supported [Z6]. Nonce is echoed "when provided in the authorization request" [Z7]. aud is standard. | ✔ RS256 (recommended; HS256 and PS256 are also offered, **no ES256**) [A6]. aud = client id [A7]. Nonce echo is standard OIDC: **? not confirmed on the doc page read**. Make sure the app's "JsonWebToken Signature Algorithm" is RS256, not HS256 (one Auth0 blog says HS256 is the client default: ?) [A6]. |
| 5 | client_secret_post or public PKCE | ✔ The Web app offers the methods PKCE (recommended), Code (id+secret), Post ("only use if you have no other possibilities") and Private Key JWT [Z8]. Discovery lists `client_secret_post` and `none` [Z5]. | ✔ A Regular Web App's Credentials tab offers "Client Secret (Post)", Basic, Private Key JWT or None [A8]. Discovery lists `client_secret_post` and `none` [A5]. |
| 6 | name / preferred_username / email in ID token | ✔ `preferred_username` is always in the ID token. `name` and `email` are in the ID token only for response_type id_token, **unless** "User Info inside ID Token" is enabled in the app's token settings [Z7][Z8]. Our code needs only one of the three, so the default works. | ✔ `profile` gives name and nickname; `email` gives email and email_verified, in the ID token [A9]. **No `preferred_username`** [A9][A5]. That is fine because `name` and `email` are present. |
| 7 | Redirect `https://<svc>.onrender.com/api/v2/auth/callback` | ✔ HTTPS is required unless Development mode is on. Matching is exact [Z8]. No onrender.com restriction found (absence not proven). | ✔ (?) Allowed Callback URLs. No onrender.com restriction found. **Unverified: I fetched no specific doc on this.** |
| 8a | Users / MAU | ✔ **100 daily active users** (login or token refresh), unlimited stored users [Z1][Z2]. What happens above the cap is unverified [Z9]. | ✔ 25,000 MAU [A1] |
| 8b | Applications | ? No per-app limit is stated. 1 instance, **1 administrator**, 5,000 management API requests, 3 IdPs [Z2] | ✔ 10 applications [A10] |
| 8c | Rate limits | ✔ Per IP: `/ui/*` 10 rps (ban at 15 rps over 3 min); other endpoints 50 rps [Z10] | ✔ Auth API 300/min overall; `/oauth/token` 30/s; `/userinfo` 5/min per user; Management API 2/s [A11] |
| 8d | Inactivity / suspension | ? No Zitadel policy on deleting inactive free instances was found (unverified, not confirmed absent) | ✖ **Free tenants are deleted after 150 days with no activity (admin login, user login or API call). Deletion is unrecoverable** [A12][A13] |
| 8e | Logs / branding | Audit trail is kept 1 day and logs 30 minutes on Free [Z2]. Custom domain is Pro only [Z1] | Branding: "Configurable Login Experience" is included, but "Customize Signup & Login" is not available on Free. 1 custom domain needs card verification [A1] |
| 9 | Manual users, no self sign-up, no social | ✔ Login settings have toggles "Register allowed", "External IDP allowed" and "Username/password" [Z11]. Defaults are not stated (?). Users are created in the console (standard; not separately cited). | ✔ "Disable Sign Ups" toggle per database connection [A14]. Users are created in the Dashboard (standard; not separately cited). Remove social connections from the app (Free allows at most 2 social connections [A10]; the pricing page says "unlimited" [A1]: conflict) |
| 10 | Gotchas | The issuer is the instance domain with **no trailing slash**: `https://<instance>[-]<random>.zitadel.cloud` (whether there is a hyphen is ambiguous) [Z12]. Key rotation: one active key, old keys stay in JWKS, JWKS is cached for 5 minutes [Z6]. Dev mode is needed only for http redirects [Z8]. Default notification (email) providers are "for development and testing purposes only" [Z4]. | The issuer **has a trailing slash** `https://<tenant>.eu.auth0.com/` [A5] (our code strips it). Key rotation through the Management API, 5 per day [A11]. Old keys and HS256 are a risk if the algorithm is misconfigured [A6]. One Free tenant only: deleting or replacing it blocks the name [A3][A13]. |

## Sources
- Z1 https://zitadel.com/pricing
- Z2 https://zitadel.com/pricing/detail
- Z3 https://help.zitadel.com/where-is-zitadel-cloud-data-stored
- Z4 https://zitadel.com/docs/legal/data-processing-agreement
- Z5 https://zitadel.cloud/.well-known/openid-configuration (Zitadel's own instance, used as a proxy for customer instances)
- Z6 https://zitadel.com/docs/guides/integrate/login/oidc/webkeys
- Z7 https://zitadel.com/docs/apis/openidoauth/claims
- Z8 https://zitadel.com/docs/guides/manage/console/applications-overview
- Z9 https://questions.zitadel.com/m/1420056542014738503 (community, no official overage answer)
- Z10 https://zitadel.com/docs/legal/policies/rate-limit-policy
- Z11 https://zitadel.com/docs/guides/manage/console/default-settings
- Z12 https://help.zitadel.com/customer-portal-instances
- A1 https://auth0.com/pricing
- A2 https://auth0.com/docs/get-started/auth0-overview/create-tenants
- A3 https://community.auth0.com/t/replacing-my-only-free-tenant-us-with-an-eu-tenant/205538 (community)
- A4 https://www.okta.com/trustandcompliance/
- A5 https://samples.auth0.com/.well-known/openid-configuration (public sample tenant, used as a proxy)
- A6 https://auth0.com/docs/get-started/applications/signing-algorithms ; https://support.auth0.com/center/s/article/What-s-the-difference-between-RS256-and-HS256-JWT-signing-algorithms
- A7 https://auth0.com/docs/secure/tokens/id-tokens/id-token-structure
- A8 https://auth0.com/docs/get-started/applications/confidential-and-public-applications/view-application-type
- A9 https://auth0.com/docs/get-started/apis/scopes/openid-connect-scopes
- A10 https://auth0.com/docs/troubleshoot/customer-support/operational-policies/entity-limit-policy
- A11 https://auth0.com/docs/troubleshoot/customer-support/operational-policies/rate-limit-policy/rate-limit-configurations/free-public
- A12 https://support.auth0.com/center/s/article/tenant-unban-request ; https://auth0.com/docs/secure/data-privacy-and-compliance/data-processing
- A13 https://community.auth0.com/t/free-tenant-was-deleted-due-to-inactivity-but-remains-in-the-dashboard-and-triggers-a-tenant-limit-error-when-attempting-to-create-a-new-one/202439
- A14 https://support.auth0.com/center/s/article/Disable-Signups-at-Connection-Level

## Recommendation
1. Both meet the technical requirements (3 to 7): PKCE S256, RS256 ID tokens, client_secret_post or public client, a usable name claim, and an HTTPS onrender.com callback.
2. **Zitadel Cloud Free (EU region) is the better fit:** an EU (Frankfurt) region is chosen at creation, the DPA is part of the free terms, it supports ES256 and RS256, and no inactivity-deletion policy was found.
3. Main Zitadel risk: whether signup asks for a card is unverified, and Free allows only 1 admin, 1-day audit and 30-minute log retention. For the claims, use `preferred_username` or enable "User Info inside ID Token" to get name and email.
4. Main Auth0 risk: **an inactive Free tenant is deleted after 150 days, unrecoverably**, and only one Free tenant is allowed. It is also unverified whether the DPA applies to Free, and HS256 must not be left as the app's algorithm.
5. Before committing: sign up by hand (a human step) to confirm no card is needed, then read the live `/.well-known/openid-configuration` of the created instance.
