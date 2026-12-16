# Local verification and browser smoke test

Run the Python suite and deterministic evaluation before publishing:

```powershell
python -m pytest -q
python scripts/run_evaluation.py
```

Start the local application in another terminal:

```powershell
$env:PYTHONPATH = "src"
uvicorn lead_automation.api:app --reload
```

## Playwright smoke test

The diagnostics server check deliberately does not claim browser rendering success. Verify the running dashboard with Playwright from temporary local tooling (do not commit `node_modules`):

```powershell
npx playwright install chromium
npx playwright codegen http://127.0.0.1:8000
```

Confirm that the page loads without console errors, run a synthetic scenario, open the lead drawer, run **System Diagnostics**, expand a result, and download the JSON report. In production, first establish the secured operator session through an approved operator client; do not type or embed `OPERATOR_SECRET` in dashboard code.

An automated smoke test should assert that the dashboard and diagnostics section load, backend counts match rendered counts, the download uses the returned `run_id`, and any browser console error fails the test.
