# Codex / Antigravity handoff prompt

Open this folder as the workspace and act as a senior reviewer/engineer for the Prewise Digital AI Engineer assessment.

1. Read `README.md`, `AGENTS.md`, all source files, prompts, tests and docs before changing anything.
2. Run `pytest -q` and `python scripts/run_evaluation.py`; fix real bugs, not metric wording. Keep an honest distinction between the offline deterministic baseline and any live Gemini comparison.
3. Audit `src/lead_automation/` for correctness around cross-source dedupe, same-event idempotency, duplicate outbox entries, consent, sticky opt-out, state transitions, error queue, bounded LLM retry and injection resistance. Add tests for every fix.
4. Audit `static/index.html` for XSS and mobile usability. Use `textContent` for untrusted lead content; don't render lead text as HTML.
5. Verify clean startup with no `GEMINI_API_KEY`. Verify the optional Gemini path uses schema-constrained JSON and the prompt versions in `prompts/`.
6. Verify `render.yaml`/`docs/DEPLOYMENT.md` and avoid storing DB/API/webhook secrets in Git. Do not attempt real messages or meetings.
7. Improve observability and accessibility only when it does not introduce new paid services or weaken guardrails.
8. Regenerate reports after code changes and produce a concise list of changed files, tests, known limitations and manual account setup still required.

## System diagnostics

The dashboard's System Diagnostics panel uses `POST /api/diagnostics/run`. It must remain isolated: synthetic inputs, a temporary SQLite database, simulated delivery only, no live Gemini call by default, and no mutation of the CRM database. In production it requires the signed operator session minted by `POST /api/operator/diagnostic-session` using `X-Operator-Secret`, plus `X-CSRF-Token`; never add the operator secret to the browser. The report endpoint is `GET /api/diagnostics/{run_id}` and reports are intentionally in-memory and sanitized.

Do not invent external service credentials, deployment URLs or successful hosting. Ask the developer for access only when a real account action requires it.


## Deployment completion (only after local review passes)

1. Confirm the owner has created the intended public GitHub repository; never guess a repository name or publish to an unrelated repository.
2. Ensure `.env`, database files, credentials and real personal data are excluded from Git.
3. Deploy the `render.yaml` Blueprint only after GitHub and Neon are ready. Store `DATABASE_URL`, `GEMINI_API_KEY`, `WEBHOOK_SECRET`, and `DATA_HASH_SECRET` as deployment secrets/environment variables.
4. Do not invent or report an onrender.com URL before Render reports a successful deployment. Verify `/health` and the four demo scenarios on the real public URL.
5. Capture the actual deployment URL and include it with the GitHub URL and demo video URL in the final submission checklist.
6. Do not submit while the required live prompt A/B is unrun/failed unless the candidate clearly discloses the limitation and confirms the employer accepts it.
