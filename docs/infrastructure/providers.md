# Provider research (2026-12-05)

Every row was read from the provider's official page on 2026-12-05. **✔** = re-checked by a
second, independent read of the same official page (quotes kept in the PR). Anything the page did
not state is marked *unverified*. Prices are planning data, not an authorisation to buy.

## Compute: API and workers

| Provider | Free resources | Sleep | Always-on worker without HTTP | Card | When the free quota ends | Source |
|---|---|---|---|---|---|---|
| **Render Free web service** ✔ | 512 MB, 0.1 CPU (shared); 750 instance-hours per **workspace** per month | after 15 min without inbound traffic; about 1 min to wake; "might restart … at any time"; ephemeral filesystem, no disk | **No**: "Other service types don't support Free instances" (workers start at $7/mo) | not required | all Free services of the workspace are **suspended** until the next month | https://render.com/docs/free · https://render.com/pricing |
| Koyeb Free | 0.1 vCPU, 512 MB, 1 instance per org | scale to zero after 1 h idle | **No** ("can't be used as Worker Services") | yes ($29 hold) | other usage billed automatically | https://www.koyeb.com/docs/reference/instances · https://www.koyeb.com/docs/faqs/pricing |
| Railway Free | $5 usage/month; 0.5 GB / 1 vCPU per service | sleeps without **outbound** traffic, so a polling worker stays up | yes, until the credit is used | no | services stop (no charge) | https://docs.railway.com/reference/pricing/plans |
| Fly.io | $1 without card; $5/month with a card | runs continuously if configured | yes | **yes** for more than $1 | pay as you go | https://docs.fly.io/about/pricing |
| Google Cloud Run | request-based: 180k vCPU-s, 360k GiB-s, 2M requests; worker pools: 384k vCPU-s | scales to zero; request-based CPU only during requests | only instance-based billing or worker pools: about $11.61/mo for 1 vCPU/512 MiB all month (Google's example) | billing account | overage billed | https://cloud.google.com/run/pricing |
| GCE e2-micro | 1 VM/month, 30 GB disk | always on | yes | billing account | overage billed | https://docs.cloud.google.com/free/docs/free-cloud-features (US regions only) |
| Oracle Always Free | 2 AMD micro VMs (1/8 OCPU, 1 GB) or Ampere A1 up to 2 OCPU/12 GB | **idle VMs reclaimed** (7-day p95 CPU, network and A1 memory < 20 %) | yes | yes (verification hold) | not charged unless upgraded | https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm |
| Vercel Hobby | functions up to 300 s | serverless | no (no containers, no long process) | — | — | https://vercel.com/docs/functions/limitations |
| Cloudflare | Containers need Workers Paid ($5/mo) | — | no on Free | — | — | https://developers.cloudflare.com/containers/pricing/ |

**Conclusion.** No provider runs a permanently free, always-on background worker without a
payment card. Railway Free comes closest (no card, stops when $5 is used).

## Managed PostgreSQL

| Provider | Storage | Compute | Connections / pooler | Roles and RLS | Expiry / backups | Source |
|---|---|---|---|---|---|---|
| **Neon Free** ✔ | 1 GB per project | **100 CU-hours per project/month** (0.25 CU for 400 h); scale to zero after 5 min, **cannot be disabled**; "When you run out … your compute is suspended" | PgBouncer transaction mode, protocol prepared statements (`max_prepared_statements=1000`); direct connections | no true superuser; console roles are in `neon_superuser` (CREATEROLE, BYPASSRLS); roles made with SQL `CREATE ROLE` are **not** | no expiry; restore window 6 h | https://neon.com/docs/introduction/plans · https://neon.com/docs/manage/roles · https://neon.com/docs/connect/connection-pooling |
| **Supabase Free** ✔ (connections) | 500 MB | shared nano, always on; project **paused after 1 week of inactivity** | direct connection **IPv6 only**; shared pooler IPv4: session mode 5432 supports prepared statements, transaction mode 6543 does **not** | custom roles are subject to RLS unless BYPASSRLS | no backups on Free | https://supabase.com/docs/guides/database/connecting-to-postgres · https://supabase.com/pricing |
| Aiven Free | 1 GB | 1 CPU / 1 GB; may be powered off when idle; Aiven may change region | **max 20 connections, no pooler** | *unverified* | no expiry | https://aiven.io/docs/products/postgresql/concepts/pg-free-tier |
| Render Postgres Free ✔ | 1 GB | — | — | *unverified* | **expires after 30 days** (+14 days grace), no backups | https://render.com/docs/free |

## Optional services

| Need | Option | Free terms | Card | Verdict for TRACE | Source |
|---|---|---|---|---|---|
| Redis | Upstash | 256 MB, 500K commands/month, TCP + REST, archived after 30 days idle | not stated | **deferred**: no use case today (see architecture.md) | https://upstash.com/pricing/redis |
| Redis | Render Key Value | 25 MB, **no persistence** | — | deferred | https://render.com/docs/free |
| Kafka | Aiven Kafka free | 250 KiB/s in/out, 5 topics × 2 partitions | no | **deferred**; the PostgreSQL outbox is the boundary | https://aiven.io/docs/products/kafka/free-tier/kafka-free-tier |
| Kafka | Confluent Cloud | first eCKU free, data and storage billed | — | rejected (billed usage) | https://www.confluent.io/confluent-cloud/pricing/ |
| Kafka | Redpanda Serverless | $100 credit for 30 days, then deleted | no | rejected (expires) | https://docs.redpanda.com/redpanda-cloud/get-started/cloud-overview/ |
| Kafka | Upstash Kafka | discontinued | — | rejected | https://upstash.com/blog/workflow-kafka |
| OIDC | Zitadel Cloud | 100 daily active users, unlimited organisations, EU residency | not stated | **compatible** with TEN-02 (Aya 1 decides) | https://zitadel.com/pricing |
| OIDC | Auth0 | 25,000 MAU, 5 organisations | no | compatible | https://auth0.com/pricing |
| OIDC | Clerk | 50,000 retained users, 100 orgs | no | compatible (OIDC IdP: auth code + PKCE) | https://clerk.com/docs/advanced-usage/clerk-idp |
| OIDC | Keycloak self-hosted | needs about 1,250 MB RAM per pod | — | does not fit a 512 MB free host | https://www.keycloak.org/high-availability/multi-cluster/concepts-memory-and-cpu-sizing |
| Errors | Sentry Developer | 5K errors/month, 30 days, 1 user | not stated | optional | https://sentry.io/pricing/ |
| Metrics/logs/traces | Grafana Cloud Free | 10K series, 50 GB logs, 50 GB traces, 14-day retention | no | optional (PLT-06); OTLP direct export for non-production | https://grafana.com/pricing/ · https://grafana.com/docs/grafana-cloud/send-data/otlp/send-data-otlp/ |
| Object storage | Cloudflare R2 | 10 GB, no egress fees; subscription checkout, card very likely | likely | **deferred**: nothing stores files | https://developers.cloudflare.com/r2/pricing/ |
| Custom domain | Render Free | custom domains and managed TLS on Free | — | optional | https://render.com/docs/free |

## Gemini API (runtime AI)

| Fact | Source |
|---|---|
| ✔ **"You may use only Paid Services when making API Clients available to users in the European Economic Area, Switzerland, or the United Kingdom."** (Gemini API Additional Terms, Use Restrictions, effective 2026-03-23) | https://aistudio.google.com/docs/terms |
| ✔ Unpaid Services: content is used "to provide, improve, and develop Google products"; "human reviewers may read, annotate, and process your API input and output"; "Do not submit sensitive, confidential, or personal information" | https://aistudio.google.com/docs/terms |
| Free tier lists several Flash / Flash-Lite models; per-model free RPM/RPD are shown only in the AI Studio console (*unverified* here) | https://aistudio.google.com/docs/pricing · https://aistudio.google.com/docs/rate-limits |
| Quota exhaustion is HTTP 429 (`rate_limit_exceeded`, `quota_exceeded`) | https://aistudio.google.com/docs/api-errors |
| The Python SDK retries by itself: `google-genai` 3.7.0 (the locked version) makes **up to 5 attempts** per call unless `HttpRetryOptions(attempts=1)` is passed (read from the installed package source) | `google/genai/_api_client.py` |

**Consequence.** An anonymous public demo reachable from the EU must not call the Gemini free
tier. The public demo keeps `TRACE_LLM_ENABLED=false` (as deployed). Live AI is limited to
supervised local runs until the team decides otherwise (CLAUDE.md §5 forbids paid AI).
