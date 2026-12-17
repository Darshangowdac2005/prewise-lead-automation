# LeadFlow Intelligence — Guardrailed Agentic Lead Automation

**A runnable evaluation prototype for the Prewise Digital AI Engineer (AI Workflows) assessment.**

LeadFlow turns Instagram-style and website-style enquiries into a single, auditable lead workflow:

> **Capture → Qualify → Store → Score → Act**

It combines schema-constrained LLM extraction (optional Gemini) with deterministic scoring, a code-enforced state machine, a persistent CRM, duplicate/idempotency controls, a policy-first router, an outbox and an error queue. It includes a responsive operations dashboard (lead inbox, audit timeline, policy controls and operator reliability queue) and a repeatable 30-case synthetic evaluation harness.

> **Demo safety:** all bundled examples are synthetic. Follow-ups are recorded in a simulated outbox; this project does not send real emails, WhatsApp messages, Instagram DMs or calendar invitations. A Hot lead gets a safe consultation invitation with an optional booking URL. No meeting availability is invented and no meeting is claimed to be booked.

## What is implemented

| Assessment requirement | Implementation |
|---|---|
| Two lead sources | `/webhooks/instagram`, `/webhooks/website`, and dashboard simulators |
| One normalized schema | Pydantic `WebhookEnvelope` and `NormalizedLead` |
| Structured extraction | Gemini JSON/schema output + Pydantic validation; bounded repair; deterministic fallback |
| CRM and deduplication | SQLAlchemy tables; SQLite locally and Postgres/Neon in deployment; keyed HMAC digests of email/phone/handle keys |
| Idempotency | Processed-event ledger and unique outbox idempotency keys |
| Lead scoring | Weighted 100-point rubric; code-only score thresholds and reason/signals/confidence |
| Workflow state | Explicit allowed transitions enforced by `state_machine.py` |
| Routing | Hot consultation invitation; Warm personalised follow-up/clarification; Cold nurture/park; low-confidence/sensitive human handover |
| Guardrails | Injection treated as untrusted data; deterministic opt-out/human/complaint detectors; no-consent suppression; message cap |
| Reliability | LLM fallback, bounded validation repair, bounded outbox retries, human handover on delivery exhaustion, error queue and safe webhook retry behavior |
| Audit and privacy | Activity history records model, prompt version, decision and action; contact identifiers are hashed for matching; PII is masked in event/error logs |
| Evaluation | 30 synthetic records, confusion matrix, per-class precision/recall/F1, extraction/routing/duplicate metrics, latency and prompt A/B option |
| Product artefacts | Workflow diagram, scoring rubric, mini PRD, reflection, prompt pack and demo walkthrough |

## Architecture

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the sequence diagram, data model, failure paths and trust boundaries.

## Quick start (local)

Requires Python 3.11 or newer.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

# 2. Install dependencies
python -m pip install -r requirements.txt

# 3. Configure environment
copy .env.example .env   # Windows PowerShell
# cp .env.example .env   # macOS/Linux

# 4. Start the dashboard/API
$env:PYTHONPATH = "src"  # Windows PowerShell
# export PYTHONPATH=src  # macOS/Linux
uvicorn lead_automation.api:app --reload
```

Open `http://127.0.0.1:8000`. API documentation is at `/docs`; liveness is `/health`. On Windows, `run_windows.bat` creates a virtual environment, installs dependencies, copies `.env.example` to `.env` if needed and starts the app.

No API key is required to run the app or its deterministic evaluation. Without a Gemini key, the dashboard clearly reports **deterministic fallback** mode. To enable live extraction, add a Gemini Developer API key to `.env` and set `LLM_MODE=auto`. The configured `gemini-3.5-flash-lite` model is listed as a stable Gemini API model and its Standard free-tier input/output tokens are currently marked free of charge; availability and quotas are project-specific. Google states that free-tier content may be used to improve its products, so keep this assessment on synthetic data only. Never commit `.env` or paste credentials into the repository. See the [official model list](https://ai.google.dev/gemini-api/docs/models) and [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing).

### Run tests and the offline evaluation

```bash
pytest -q
python scripts/run_evaluation.py
```

The evaluation writes:

- `reports/evaluation_latest.json` — machine-readable metrics and all case-level results.
- `reports/evaluation_report.md` — readable report with class metrics, confusion matrix and failure analysis.

The baseline is intentionally deterministic and costs **$0 in model API calls**. The bundled synthetic set is curated; a perfect score on it is a regression/smoke-test result, not evidence of production generalisation. The report labels the evaluator as `offline_deterministic` so it cannot be mistaken for an LLM benchmark. The live prompt A/B run compares `extraction_v1.md` and `extraction_v2.md` on the exact same 30 cases and requires a Gemini key; do not claim it has run until the saved report shows `status: completed`.

### Optional live prompt comparison

Set `GEMINI_API_KEY` and run:

```bash
curl -X POST "http://127.0.0.1:8000/api/evaluate?compare_prompts=true"
# or, from the project root after placing GEMINI_API_KEY in .env:
python scripts/run_prompt_ab.py
```

This runs prompt v1 and v2 on the same 30 synthetic cases. It can consume Gemini quota; the number of requests depends on duplicate/replay cases and bounded output-repair retries, so run it only when API quota is available. The report includes token usage and latency. To estimate API cost, set `GEMINI_INPUT_COST_PER_1M_USD` and `GEMINI_OUTPUT_COST_PER_1M_USD` using the current pricing for the model/project you actually use. If those values are unset, the report does not invent a price. The completed comparison for this assessment is recorded in `reports/evaluation_report.md`.

## Try the workflow with curl

### Website-style payload

```bash
curl -X POST http://127.0.0.1:8000/webhooks/website \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_LOCAL_WEBHOOK_SECRET" \
  -d '{
    "event_id":"website-demo-001",
    "payload":{
      "name":"Aarav Demo",
      "email":"aarav@example.test",
      "phone":"+919876500001",
      "company":"Northstar Fintech",
      "consent_to_contact":true,
      "message":"I am the founder. We need a secure fintech web application. Budget ₹2 lakh and delivery within 2 weeks."
    }
  }'
```

### Instagram-style payload

```bash
curl -X POST http://127.0.0.1:8000/webhooks/instagram \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_LOCAL_WEBHOOK_SECRET" \
  -d '{
    "event_id":"instagram-demo-002",
    "payload":{
      "full_name":"Meera Demo",
      "username":"@meera_demo",
      "email":"meera@example.test",
      "consent_to_contact":true,
      "text":"I lead operations. We need a website with appointment booking. Budget is still being discussed; start in 2 months."
    }
  }'
```

For the public dashboard simulator, use `POST /api/demo/ingest` with a body containing `source`, `event_id`, and `payload`. This endpoint is rate-limited and intended only for the synthetic examples/custom demo input.

## API surface

| Endpoint | Purpose |
|---|---|
| `GET /` | Operations dashboard |
| `GET /health` | Liveness and provider/database mode |
| `POST /webhooks/instagram` | Protected Instagram-style webhook simulator |
| `POST /webhooks/website` | Protected website-style webhook simulator |
| `POST /api/demo/ingest` | Rate-limited dashboard demo input |
| `GET /api/leads` / `GET /api/leads/{id}` | CRM inbox and lead detail/audit history |
| `GET /api/metrics` | Dashboard KPIs |
| `GET /api/activity` | Recent workflow activity |
| `GET /api/errors` | Error queue |
| `POST /api/errors/{id}/resolve` | Resolve an error-queue item |
| `POST /api/leads/{id}/opt-out` | Operator opt-out control |
| `POST /api/evaluate` | Offline evaluation; optionally `?compare_prompts=true` |
| `POST /api/operator/diagnostic-session` | Mint a short-lived secured operator diagnostics session using `X-Operator-Secret` |
| `POST /api/diagnostics/run` | Execute isolated synthetic component diagnostics |
| `GET /api/diagnostics/{run_id}` | Retrieve the in-memory sanitized JSON report for a diagnostic run |
| `GET /api/scenarios` | Bundled demo scenarios |

### System diagnostics

The dashboard includes **System diagnostics**, an isolated check suite covering infrastructure, workflow, security, reliability and dashboard assets. Each run gets a UUID and exercises synthetic records in a temporary SQLite database with the simulated delivery adapter, then removes that test state. In production, the suite also performs read-only connectivity and schema checks against the configured PostgreSQL database; it does not inspect or modify CRM lead records. Standard diagnostics do not invoke Gemini.

Reports use only `PASS`, `FAIL`, `WARN`, and `SKIPPED`; they include sanitized explanations, per-check timing, counts and run metadata. The dashboard can download the response as JSON. If Gemini is not configured, its provider-mode check is a warning because deterministic extraction remains available. When Gemini is configured, the provider-mode check is skipped because the standard suite avoids live calls and quota use.

In production, diagnostics require a short-lived signed HttpOnly operator session plus a SameSite CSRF token. The session is minted only by an operator client that supplies `X-Operator-Secret`; that secret is never embedded in dashboard JavaScript. In local development without an operator secret, isolated diagnostics remain available for the assessment demo. Runs are rate-limited and overlapping runs return `409`.

`POST /api/diagnostics/live-provider` is a separate protected, opt-in Gemini structured-output probe. It uses one synthetic payload (with the qualifier's bounded repair behavior) and never changes CRM state. A one-off AI-02 live extraction check passed with synthetic data; `DIAGNOSTICS_LIVE_PROVIDER_TEST_ENABLED` is now `false`. This probe is separate from the live prompt A/B comparison, which was run on the same 30 synthetic cases and is documented in the evaluation report. Ordinary diagnostics never invoke the probe.

## Free-tier deployment

The recommended demo deployment is:

- **Render Free** — FastAPI app and static dashboard.
- **Neon Free** — PostgreSQL persistence (do not use Render's ephemeral local filesystem for the only copy of CRM records).
- **Gemini Developer API** — optional; use only if the model/project offers free-tier quota. The app remains useful without it.

Detailed steps and environment variables are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md). A `render.yaml` Blueprint is included. Free hosting is suitable for an assessment demo, not an uptime or production guarantee. Render free services can sleep after inactivity; the first request after sleep may take longer.

For a production deployment, configure `OPERATOR_SECRET` separately from `WEBHOOK_SECRET`. Error resolution, manual opt-out, and the quota-consuming live prompt A/B request require this value in the `X-Operator-Secret` header. Never embed it in the public dashboard; ordinary offline evaluation remains public and makes zero model calls.

## Key design decisions and assumptions

1. **LLM extracts; code decides.** The model cannot choose the lead score, state transition or outreach route. The weighted score and all policy gates are application code.
2. **Evidence-only extraction.** Unknown budget, timeline and authority remain `null`. Non-INR/unspecified currencies are never silently converted to INR. No inference from a name, domain, handle or location.
3. **Conservative outbound policy.** The lead must have explicit `consent_to_contact=true`; missing consent suppresses all automated outbound messages but is not incorrectly stored as an opt-out.
4. **Opt-out is sticky.** Once opted out, a cross-channel duplicate cannot re-enable outreach.
5. **Sensitive requests bypass sales automation.** Complaints, legal threats and human requests are routed to the named owner immediately.
6. **Message budget.** At most `MAX_AUTOMATED_MESSAGES` automated messages per lead. The outbox idempotency key prevents duplicate action messages.
7. **No live channel delivery in this prototype.** The outbox is the adapter boundary. A production adapter can connect an approved email/WhatsApp provider after consent and legal review.
8. **Hot booking.** `BOOKING_URL` is optional. If unset, the invitation asks for two or three preferred time windows and explicitly says that the team will confirm availability.
9. **Synthetic data only in the public demo.** Do not submit customer PII to the public simulator. Real webhook integrations must use a secret, HTTPS, suitable retention controls and a real privacy review.
10. **Model choice.** `GEMINI_MODEL` is configurable because model availability and pricing change; use a model currently enabled for the chosen AI Studio project. The configured default is `gemini-3.5-flash-lite` but may be changed without code edits.

## Current deployment and verification

- **Dashboard:** [https://leadflow-intelligence-kuiu.onrender.com](https://leadflow-intelligence-kuiu.onrender.com)
- **API documentation:** [https://leadflow-intelligence-kuiu.onrender.com/docs](https://leadflow-intelligence-kuiu.onrender.com/docs)
- **Production evaluation fix:** isolated evaluation SQLite is explicitly allowed only for the temporary test database; the live CRM remains on managed PostgreSQL.
- **Local tests:** `pytest -q` — **27 passed**.
- **GitHub Actions:** push workflow run **#4** completed successfully.
- **Production database and extraction:** PostgreSQL; Gemini extraction works with `gemini-3.5-flash-lite`.
- **Production standard diagnostics:** **32 PASS, 0 FAIL, 0 WARN, 2 SKIPPED**. `AI-01` is skipped because the standard suite does not make live Gemini calls; `UI-03` is skipped because server-side diagnostics do not run browser automation. The separate one-off **AI-02** live Gemini structured extraction check passed on synthetic data; the live-provider diagnostic flag is now disabled.
- **Browser walkthrough verification:** production dashboard loaded; Hot, Warm, Cold, adversarial and complaint scenario requests each returned HTTP 200; all five detail drawers opened; no browser page errors or failed requests were recorded. `UI-03` remains skipped in the server-side diagnostics because those diagnostics do not launch a browser.
- **Offline evaluation:** 30 curated synthetic cases; 100% classification, Hot recall, routing and annotated-field accuracy on this set. This is a deterministic regression result, not a measure or prediction of production accuracy.
- **Gemini prompt A/B:** completed on the same 30 cases with `gemini-3.5-flash-lite`. V1 selected under the documented priority rule: 100% classification accuracy and Hot recall, 94.9% annotated-field accuracy, 96.7% routing. V2: 96.7% classification accuracy, 88.9% Hot recall, 100% field extraction and 90.0% routing. V2 had lower p95 latency (2.04 s vs 4.37 s); V1 was selected because the rubric prioritises Hot recall and overall accuracy. See `reports/evaluation_report.md` for per-case failures and token usage. Cost was not calculated because model price environment variables were not configured.

These are assessment verification results, not production performance claims. Continue to use synthetic data only; the public demo has no real channel delivery and the outbox remains simulated.

## Assessment evidence

- [`docs/SCORING_RUBRIC.md`](docs/SCORING_RUBRIC.md) — one-page lead scoring rubric and rationale.
- [`docs/MINI_PRD.md`](docs/MINI_PRD.md) — users, MVP scope, automation/human boundary, metrics and risks.
- [`docs/REFLECTION.md`](docs/REFLECTION.md) — limitations, cost/latency and next steps.
- [`docs/TESTING.md`](docs/TESTING.md) — local verification and Playwright smoke-test instructions.
- [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) — timed 3–5 minute screen-recording plan.
- [`reports/evaluation_report.md`](reports/evaluation_report.md) — generated synthetic evaluation.
- [`prompts/`](prompts/) — versioned extraction prompts.

## AI coding assistant disclosure

ChatGPT coding assistance was used to accelerate scaffolding, documentation and test authoring. The applicant should review every file, run the test/evaluation commands, understand the scoring rules and be ready to explain design trade-offs in the 30-minute walkthrough. If Codex/Antigravity is used for the final local audit, disclose that separately and update this note. See [`AGENTS.md`](AGENTS.md) for the audit checklist.

## License

Assessment prototype. Add an explicit open-source license only if you intend to grant one; otherwise the repository is published without an explicit license grant.
