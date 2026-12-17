# Testing and verification

## Verified results

- **Local tests:** `pytest -q` — **27 passed**.
- **GitHub Actions:** push workflow run **#4** completed successfully.
- **Production evaluation fix:** isolated evaluation SQLite is explicitly allowed only for the temporary test database; the live CRM remains on managed PostgreSQL.
- **Production dashboard:** [https://leadflow-intelligence-kuiu.onrender.com](https://leadflow-intelligence-kuiu.onrender.com)
- **Production API documentation:** [https://leadflow-intelligence-kuiu.onrender.com/docs](https://leadflow-intelligence-kuiu.onrender.com/docs)
- **Production database:** PostgreSQL.
- **Gemini extraction:** verified with `gemini-3.5-flash-lite`.
- **Production standard diagnostics:** **32 PASS, 0 FAIL, 0 WARN, 2 SKIPPED**.

The two skipped standard checks are:

- `AI-01` — the provider-mode check skips live Gemini requests during ordinary diagnostics to avoid unexpected quota use. Separately, the one-off `AI-02` live structured-extraction check passed using a synthetic payload. `DIAGNOSTICS_LIVE_PROVIDER_TEST_ENABLED` is now `false`; do not invoke the live-provider endpoint.
- `UI-03` — server-side diagnostics do not launch a browser or verify frontend rendering. Playwright/browser verification remains outstanding and must not be reported as completed.

The live prompt A/B comparison has been completed on the same 30 synthetic leads using `gemini-3.5-flash-lite`. V1 achieved 100% classification accuracy and 100% Hot recall, with 94.9% annotated-field extraction and 96.7% routing correctness. V2 achieved 96.7% classification accuracy, 88.9% Hot recall, 100% annotated-field extraction and 90.0% routing correctness. V2 was faster (p95 2.04 seconds vs V1 4.37 seconds), but V1 was selected under the predeclared rule prioritising Hot recall and overall accuracy. See `reports/evaluation_report.md` for full metrics and failure analysis. Cost was not calculated because Gemini input/output price environment variables were not configured. This comparison is separate from the successful one-off AI-02 extraction check.

The offline evaluation uses **30 curated synthetic cases**. Its perfect score is specific to that set and is not production accuracy or a prediction of production performance.

## Re-run local verification

From the repository root in an activated Python 3.11+ environment:

```powershell
pytest -q
python scripts/run_evaluation.py
```

The offline evaluator writes `reports/evaluation_latest.json` and `reports/evaluation_report.md`. It uses synthetic data and deterministic scoring/routing; inspect the case-level results and category quotas when evaluating changes.

To start the dashboard locally:

```powershell
$env:PYTHONPATH = "src"
uvicorn lead_automation.api:app --reload
```

## Safe production diagnostics workflow

1. Open the production dashboard and use **Run Complete System Check**.
2. Authenticate only as an authorized operator using the dashboard's password dialog. The browser sends the secret in the `X-Operator-Secret` header to mint a short-lived session. The session cookie is HttpOnly; the dashboard then uses the returned CSRF token and same-origin cookies for the diagnostics request.
3. Keep the secret out of source, browser console, screenshots, recordings, command history and persistent browser storage. Do not display `OPERATOR_SECRET`, API keys, or `.env`.
4. Review the report counts and skipped-check explanations. Standard diagnostics use synthetic records and simulated delivery in a temporary SQLite database; production checks of the configured PostgreSQL database are read-only connectivity and schema checks and do not inspect or modify CRM lead records.
5. Do not enable or call the disabled live-provider diagnostic endpoint as part of the standard run. Its one-off synthetic AI-02 check has already passed; ordinary diagnostics do not make Gemini requests.

## Playwright browser walkthrough verification

The production browser walkthrough was recorded and checked with Playwright. The dashboard loaded, all five synthetic scenarios (Hot, Warm, Cold, adversarial and complaint) returned HTTP 200, all five detail drawers opened, and there were no browser page errors or failed requests. The server-side `UI-03` diagnostic remains skipped because that separate diagnostic suite does not launch a browser. For any future UI changes, use temporary local tooling and do not commit `node_modules`:

```powershell
npx playwright install chromium
npx playwright codegen https://leadflow-intelligence-kuiu.onrender.com
```

Verify that the page loads without console errors, run the Hot, Warm, Cold and adversarial synthetic scenarios, inspect lead details/audit history and simulated outbox behavior, run standard diagnostics, expand a result and download its JSON report. Keep operator secrets off-screen and never use real personal data. An automated browser check should fail on console errors and confirm the rendered counts and downloaded report's `run_id`.
