# Free-tier deployment — Render + Neon

This is a practical assessment-demo setup. Free-tier limits and eligibility can change; confirm the current terms in each provider dashboard before deploying. It is not a production SLA.

## Why this combination

- **Render Free** hosts the FastAPI application and static dashboard. Free web services can spin down after inactivity, so the first request after an idle period may have a cold start. Local filesystem changes are not durable across service restarts/redeployments; use an external database for CRM persistence.
- **Neon Free** provides a managed Postgres database suitable for this low-volume demo. Current published Free limits include 1 GB database storage per project and 100 CU-hours per project/month; compute scales to zero after 5 minutes idle. Check the [Neon Free plan limits](https://neon.com/docs/introduction/plans) before deployment. Use its connection string as `DATABASE_URL`.
- **Gemini Developer API** is optional. The app starts and runs end-to-end with the deterministic provider. The configured Gemini 3.5 Flash-Lite model is currently listed as stable and its standard free tier is marked free of charge, but project-level access/rate limits can vary. Google states free-tier content may be used to improve its products: use synthetic records only. See [models](https://ai.google.dev/gemini-api/docs/models) and [pricing](https://ai.google.dev/gemini-api/docs/pricing). A live LLM key is needed for structured LLM extraction and the prompt A/B evaluation.

## 1. Create the Neon database

1. Create a free Neon project in the closest supported region.
2. Create/select the default database and role.
3. Copy the pooled connection string if the dashboard recommends it for serverless workloads. Keep the password private; do not paste it into chat, commit it, or store it in `.env.example`.
4. Convert/use the SQLAlchemy-compatible URL form:

   ```text
   postgresql+psycopg://ROLE:PASSWORD@HOST/DBNAME?sslmode=require
   ```

   The application also normalises `postgresql://` / `postgres://` URLs to the `psycopg` driver.

## 2. Create the Render web service

1. Push this repository to a public GitHub repository.
2. In Render, select **New → Blueprint** and connect that repository. Render reads `render.yaml`.
3. The Blueprint creates a Python web service in the Singapore region on the Free instance plan.
4. In the service Environment tab, set these values. The secret values must be entered in Render's dashboard or a secret manager, not committed to Git:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Neon connection string (secret) |
   | `GEMINI_API_KEY` | Optional; leave unset for deterministic mode |
   | `GEMINI_MODEL` | `gemini-3.5-flash-lite` or a model currently enabled for your AI Studio project |
   | `LLM_MODE` | `auto` (or `offline` to force no model use) |
   | `BOOKING_URL` | Optional approved booking link; leave blank to ask for preferred windows |
   | `WEBHOOK_SECRET` | Generated automatically by the Blueprint |
   | `OPERATOR_SECRET` | Generated automatically; required for protected operator API calls and live prompt A/B |
   | `DIAGNOSTICS_RATE_LIMIT` | `3`; maximum diagnostic runs per client during the rate window |
   | `DIAGNOSTICS_RATE_WINDOW_SECONDS` | `300`; diagnostic rate-limit window |
   | `DIAGNOSTICS_LIVE_PROVIDER_TEST_ENABLED` | `false`; enable only for an intentional, protected synthetic Gemini connectivity check |
   | `DATA_HASH_SECRET` | Generated automatically; keep stable to preserve contact deduplication |
   | `APP_ENV` | `production` |
   | `MAX_AUTOMATED_MESSAGES` | `2` |
   | `MAX_DELIVERY_ATTEMPTS` | `2` |

5. Deploy. Wait for `/health` to return `{"status":"ok", ...}`.
6. Open the Render service URL; the dashboard is at `/`, API docs at `/docs`.

## 3. Manual deployment alternative

If you do not use Blueprints, create a **Web Service** from the GitHub repository and set:

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn lead_automation.api:app --host 0.0.0.0 --port $PORT`
- Environment: `PYTHONPATH=src`, `DATABASE_URL=<Neon URL>`, `APP_ENV=production`, `WEBHOOK_SECRET=<random secret>`, and optional Gemini/booking values.

## 4. Verify the deployment

```bash
curl https://YOUR-APP.onrender.com/health
curl -X POST "https://YOUR-APP.onrender.com/api/evaluate" \
  -H "Content-Type: application/json" -d '{}'
```

Then open the dashboard and run the Hot/Warm/Cold/Adversarial scenarios. Confirm that the DB indicator says PostgreSQL and provider shows Gemini or deterministic fallback as intended.

## 5. Webhook clients

The Instagram and website webhook routes require `X-Webhook-Secret` when `WEBHOOK_SECRET` is set. Example:

```bash
curl -X POST https://YOUR-APP.onrender.com/webhooks/website \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_SECRET" \
  -d '{"event_id":"web-101","payload":{"name":"Demo Lead","email":"lead@example.test","consent_to_contact":true,"message":"I am founder. Need a business website, budget ₹1 lakh, within 2 weeks."}}'
```

Never commit or share either secret. Keep `DATA_HASH_SECRET` stable across deploys or existing contact-key hashes will no longer match. The dashboard simulator endpoint is separate and rate-limited; it is meant for synthetic demonstration records only.

## 6. Local Codex/Antigravity deployment checklist

1. Open the repository folder in Antigravity and let Codex inspect `AGENTS.md` and `CODEX_HANDOFF.md`.
2. Run `pytest -q` and `python scripts/run_evaluation.py` after every code change.
3. Create the public GitHub repository `prewise-lead-automation` and push the project. Confirm `.env`, database files and secrets are not staged.
4. Create a Neon project and copy its Postgres connection string into Render's `DATABASE_URL` secret.
5. In Render, choose **New → Blueprint**, connect the GitHub repository and apply `render.yaml`.
6. Set `GEMINI_API_KEY` in Render only if you want live qualification; leave it unset for deterministic mode. Set `GEMINI_MODEL=gemini-3.5-flash-lite`.
7. After the first successful deploy, open `/health`, then run the four dashboard scenarios and `/api/evaluate`. Live prompt A/B plus manual opt-out/error resolution require `X-Operator-Secret`; do not put it in the public dashboard. Copy the actual `.onrender.com` URL as the deployment link in the submission form.
8. For the mandatory model/prompt comparison, add the Gemini key to your local `.env` and run `python scripts/run_prompt_ab.py`. Save the resulting report; never claim an A/B result if the run is partial or failed.

## 7. Deployment limitations to disclose

- Render Free web services spin down after 15 minutes without inbound traffic; waking them can take about a minute. Their local filesystem is ephemeral, so keep CRM data in Neon rather than SQLite. See [Render's free service limitations](https://render.com/docs/free).
- The public dashboard is intentionally an assessment demo and does not include full user authentication/role-based CRM access.
- The public dashboard cannot perform protected operator writes in production. Use a separately authenticated operator client that sends `X-Operator-Secret`; never expose that secret in browser JavaScript.
- System diagnostics run only with a signed, short-lived operator session plus CSRF token in production. Their reports are stored in memory only, so a Render restart clears downloaded-report history; run them again after a restart.
- The demo outbox is simulated. It does not connect to a live email/WhatsApp/Instagram provider.
- The Neon database is persistent, but free-tier quotas, compute limits, and provider terms apply.
- Gemini key availability, model name, free-tier quotas and pricing depend on the current AI Studio project. Use the deterministic provider if the key/model is unavailable; do not block the app on an LLM key.
