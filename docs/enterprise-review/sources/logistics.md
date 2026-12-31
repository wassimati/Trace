# TRACE logistics research (as of 2026-12-04)

Method: WebSearch and WebFetch only. Devpost returned **HTTP 403** to direct fetches, so the hackathon facts below come from search-engine extracts of the official Devpost page, not from reading the page myself. **Open the Devpost page in a browser before relying on any hackathon detail.**

---

## 1. Zyrelyx Global AI Hackathon (2026)

**Official page:** https://zyrelyx-global-ai-hackathon.devpost.com/ (title: "Zyrelyx Global AI Hackathon: Architect, deploy, and scale next generation AI agents and autonomous SaaS. - Devpost"). Rules page https://zyrelyx-global-ai-hackathon.devpost.com/rules also returned 403. I found no separate website or lu.ma page. Several public GitHub entries name it, for example https://github.com/mukilan-rajasekar/filingdiff and https://github.com/georgeonweb3/capfleet.

What I tried: a WebFetch of the main page and of /rules (both 403); a general search; `"Zyrelyx"` as an exact phrase; domain-restricted searches on the Devpost subdomain for criteria, deadline, video and team size.

| Item | Finding (from search extracts of the Devpost page) | Status |
|---|---|---|
| Format and dates | 7-day online sprint, **Dec 1 – Dec 7, 2026**. Prize pool reported as $15,000 | Extract |
| Judging criteria | **Technical Architecture & Engineering Depth 35%** (system design, modularity, orchestration, error handling, production readiness). **Innovation & Originality 25%** (fresh idea or approach, "not a generic wrapper"). **Real-World Utility & Scalability 25%**. **Execution & Demo Clarity 15%** (working end-to-end prototype, accurate documentation, clear and well-paced walkthrough video) | **Weights CONFIRMED.** The 4th criterion's name is "Execution & Demo Clarity", not "Execution & demonstration" |
| Judging process | Judging **Dec 8 – Dec 12, 2026**. Judges "independently review codebases, live deployments, and demo videos against the published rubric". Winners announced **Dec 13, 2026** | Extract |
| Submission deadline | **Dec 7, 2026 10:30am IST**. The Devpost AI category listing shows the same moment as 12:00am EST. That is **05:00 UTC = 06:00 Morocco time** (Morocco is UTC+1 outside Ramadan, and Ramadan falls in 2027) | **CONFIRMED** (my timezone conversion) |
| Eligibility | The extract says "**Students only**" and that companies or professional organizations are excluded | **Verify urgently** if any member is not a student |
| Required items | The rubric implies a code repo, a live deployment and a demo video. I found no verbatim list of required items (repo URL, deployed URL, README) | Not found |
| Demo video max length | No length appears in any extract | Not found |
| Team size | Not found | Not found |
| Rules on AI tools and APIs | Not found. The rubric only penalises "generic wrapper" projects | Not found |
| Participants | 402 on the Devpost page, 356 on the category listing | Extract |

---

## 2. Free hosting for one Docker container (FastAPI + SPA + SQLite, ~300 MB, Py 3.12)

| Platform | Card or billing needed? | Free resources | Sleep / cold start | Persistent disk on free | Timeout / SSE | Expiry | Source |
|---|---|---|---|---|---|---|---|
| **Render** free web service | No card needed for Free web services. Without a payment method, going over bandwidth suspends all Free services for the rest of the month | 0.1 CPU / 512 MB. 750 free instance-hours per month per workspace | Spins down after **15 min** with no inbound traffic. Spin-up takes "about one minute" and shows a loading page | **No.** Ephemeral filesystem, so SQLite is lost on redeploy, restart or spin-down. Free services "cannot" attach disks | Docker supported (Dockerfile or prebuilt image). Binds `0.0.0.0:$PORT` (default 10000). WebSockets supported. Render articles cite a 100-minute maximum response and recommend SSE keepalives about every 15 s. I did not find this in the core docs | Hours reset monthly. Free Postgres (not needed) expires after 30 days | https://render.com/docs/free, https://render.com/docs/web-services, https://render.com/articles/sse-vs-websockets-llm-streaming |
| **Koyeb** free instance | **Yes.** "We require a credit card to prevent fraud and abuse" (a $29 pre-auth hold that is cancelled) | 1 free web service per org. 0.1 vCPU / 512 MB / 2 GB SSD. Frankfurt or Washington DC | Scales to zero after **1 h** with no traffic | **No volumes** on the free instance | Not found | None stated ("never be charged") | https://www.koyeb.com/docs/reference/instances, https://www.koyeb.com/docs/faqs/pricing |
| **Fly.io** | "All organizations ... require a credit card on file". The Free plan has $1 credit with no card, and $5/month once a card is added | Free plan has a limit of 3 Machines. shared-cpu-1x costs $2.19/mo (256 MB) or $3.69/mo (512 MB) | Auto-stop is optional | Volumes are paid | Not checked | $1 of credit runs out fast | https://docs.fly.io/about/pricing |
| **Hugging Face Spaces (Docker)** | **Yes, a paid plan.** The docs say: "Gradio and Docker Spaces run on compute and require a paid plan to create: PRO for personal accounts". PRO costs $9/month | CPU Basic: 2 vCPU / 16 GB, 50 GB disk that is not persistent | "Go to sleep" after a period unused on free hardware | No (not persistent) | Only ports 80, 443 and 8080 for outbound requests | n/a | https://huggingface.co/docs/hub/spaces-overview, https://huggingface.co/pricing |
| **Google Cloud Run** | **Yes.** "A Google Cloud billing account is required to access the Google Cloud Free Tier". The free trial needs a card | 2M requests, 180,000 vCPU-s and 360,000 GB-s per month | Scales to zero | No (GCS mounts only) | Not verified | Free tier is ongoing. The $300 trial lasts 90 days | https://docs.cloud.google.com/free/docs/free-cloud-features |
| **Railway** | **No card.** The Free plan is "$0 / month ... $5 of free usage per month and no credit card". The trial is a one-time $5 lasting 30 days, also with no card | Free: 1 replica, 0.5 GB RAM, 1 vCPU, 1 GB ephemeral storage, **0.5 GB volume**, 4 GB image limit, up to 3 services. Billing is $10/GB-month RAM and $20/vCPU-month | Free is meant for apps "that can sleep when idle". With Serverless enabled, a service sleeps 5–10 min after its last outbound traffic, and "the first request ... may return a 502" | **Yes, 0.5 GB volume** | Timeout not found (the specs page returned 404). Unverified GitHub accounts get "restricted outbound network access" in the Limited Trial | $5/month in usage. Behaviour once it is used up is not stated for Free | https://docs.railway.com/reference/pricing/plans, https://docs.railway.com/reference/pricing/free-trial, https://docs.railway.com/reference/app-sleeping |
| **Northflank** Sandbox | **Yes.** "A valid payment method is required to help prevent abuse" | 2 services, 2 jobs, 1 DB. Per-service CPU and RAM not stated | "Always on, no sleeping" | Volumes listed as included | Not found | None stated | https://northflank.com/pricing |

**Recommendation (no billing):**
- **Primary: Render free web service.** It needs no card, deploys Docker natively and supports long HTTP responses for SSE. It has two drawbacks. First, a cold start of about 1 min after 15 min idle, so open the app about 2 minutes before a demo or a judge visit. Second, an ephemeral filesystem, so the app must **re-seed SQLite from bundled synthetic data at startup**. 512 MB RAM should be enough for FastAPI plus static files, but this is untested.
- **Backup: Railway Free plan.** It needs no card and is the only no-card option with a persistent volume (0.5 GB). The $5/month budget means a small idle service should fit, but measure it. To get a public domain without network restrictions, connect a verified GitHub account.
- Hugging Face Docker Spaces, Koyeb, Fly.io, Cloud Run and Northflank all need a card or paid plan as of today, so they are excluded.

---

## 3. Gemini API free tier (Gemini Developer API / AI Studio)

**Note:** the docs moved. `ai.google.dev/gemini-api/docs/*` now redirects (301) to `aistudio.google.com/docs/*`.

**Free-tier models.** The pricing page has a "Free Tier" column showing "Free of charge". Source: https://aistudio.google.com/docs/pricing (page read up to about 100k of 112k characters).
- Free of charge: `gemini-4-hydrogen`, `gemini-4-live`, `gemini-4-live-translate`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-2.5-flash-lite`, the Live and TTS variants (for example `gemini-3.8-live` and `gemini-3.8-flash-tts`), `gemini-decision-1`, `gemini-embedding-2` and `gemini-embedding-001`.
- Not available on free: `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-argon`, `gemini-3.1-pro-preview`, the image models (Nano Banana), Genie 4, Gemini Omni Flash and Lyria.
- Caveat: these model names came from a summarising fetch. Check the exact IDs on the page or with `client.models.list()` before you hard-code them.

**Rate limits.** Source: https://aistudio.google.com/docs/rate-limits
- Limits are per project, not per key. RPD resets at midnight Pacific.
- The public page now lists free-tier numbers **only** for a few models: Gemini Decision 1 at 200 RPM / 50,000 TPM / 10,000 RPD; Gemini 4 Live at 65,000 TPM; Gemini 4 Live Translate at 20,000 TPM.
- For the Flash and Flash-Lite text models it gives no free-tier figures. It says limits "can be viewed in Google AI Studio" ("View your active rate limits in AI Studio").
- **Per-model free RPM/RPD for our model: not found publicly.** Read it from the AI Studio rate-limit view for our project and record it in `docs/decisions.md`.

**Tier qualification:**
- Free: "Active project or free trial; some projects need verification".
- Tier 1: "Set up and link an active billing account".

**Data use (terms):** https://aistudio.google.com/docs/terms, effective March 23, 2026.
- For Unpaid Services, "Google uses the content you submit to the Services and any generated responses to provide, improve, and develop" its products.
- "human reviewers may read, annotate, and process your API input and output".
- The pricing table's "Used to improve our products" row reads **Yes (free) / No (paid)**.
- Consequence: send synthetic data only, which the project already requires.
- Users "must be 18 years of age or older to use the APIs". Check this for every team member who holds a key.

**Regional:**
- "You may use only Paid Services when making API Clients available to users in the European Economic Area" (and the page applies the same rule to Switzerland and the UK). In that region the paid data terms apply even to unpaid use.
- Morocco is not in the EEA, but a public demo URL that EEA judges can open is technically "making API Clients available" to them. This is a grey area to note; it is not resolved here.
- The billing page says the free tier is available "in many regions" and links to an available-regions list, which I did not check.

**How to confirm a project is free tier:** https://aistudio.google.com/docs/billing
- "On the Projects page, you'll be able to see your project's tier and billing plan under the Billing Tier column."
- Paid projects show "Paid" under Plan on the API keys page.
- "AI Studio usage remains free of charge unless users link a paid API key". Moving to paid means linking a billing account and prepaying $5.
- So: check that the Billing Tier column shows Free and that no "Paid" label appears.

**SDK:** https://aistudio.google.com/docs/libraries
- The Python SDK is **`google-genai`** (`pip install google-genai`).
- `google-generativeai` is legacy, "deprecated as of November 30th, 2025".

**Structured output:** https://aistudio.google.com/docs/structured-output
- Pydantic is supported.
- The current Python example uses `client.interactions.create(..., response_format={"type":"text","mime_type":"application/json","schema": Model.model_json_schema()})` and validates with `Model.model_validate_json(...)`.
- I did not check whether `generate_content` with `response_schema` is still documented.

**Function calling:** https://aistudio.google.com/docs/function-calling ("Function calling with the Gemini API").
