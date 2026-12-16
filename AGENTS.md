# Repository instructions for Codex / Antigravity

## Goal
Build and maintain a reviewer-ready, free-tier-deployable agentic lead-automation assessment. Preserve the boundary: AI extracts facts; deterministic code scores, applies policy, transitions states and routes actions.

## Commands

```bash
python -m pip install -r requirements.txt
pytest -q
python scripts/run_evaluation.py
```

When running the app locally:

```bash
# Windows PowerShell
$env:PYTHONPATH = "src"
uvicorn lead_automation.api:app --reload
```

## Non-negotiable constraints

- Keep all bundled and public demo records synthetic; never add actual candidate, customer or personal information.
- Do not put secrets in source, docs, tests, Git history, browser console output or reports.
- Do not add automatic real-world outreach. The current outbox is simulation-only.
- Never infer budget, authority, consent, prices or meeting availability.
- Opt-out, complaint/legal threat, human-request and no-consent gates must not be weakened.
- Do not let LLM output set score, status, owner, send action or tools. Pydantic schema validation and code-based scoring/router remain authoritative.
- Keep prompt versions under `prompts/` and include model/prompt identifiers in audit records.
- Keep duplicate, same-event replay and no-duplicate-action tests passing.
- Avoid claiming that a synthetic test score predicts production performance.
- For any feature, add tests and update README/deployment/evaluation docs.

## Priority audit before submission

1. Run tests and the offline evaluation from a clean environment.
2. Inspect the evaluation JSON/report, verify all 30 labels and category quotas, and document failures honestly.
3. Review the API and dashboard for unsafe HTML insertion, leaked PII, missing consent gates and unprotected writes.
4. Check Render/Neon deployment config; never commit `.env`.
5. Verify that the public app starts when `GEMINI_API_KEY` is absent.
6. Ensure the demo video shows Hot, Warm, Cold and adversarial flows, plus the isolated evaluation results.

## Change protocol

Use small, meaningful commits. Do not claim a live LLM prompt A/B result unless the Gemini comparison was actually executed and its run output is saved. Keep free/demo limitations visible rather than hiding them.
