# 3–5 minute demo walkthrough

**Target length: about 4 minutes 30 seconds.** Use only the bundled synthetic scenarios.

**Dashboard:** [https://leadflow-intelligence-kuiu.onrender.com](https://leadflow-intelligence-kuiu.onrender.com)

Before recording, sign in for the diagnostics demonstration using the operator password dialog. Keep the password entry off-camera and never show `OPERATOR_SECRET`, API keys, `.env`, or real personal data.

| Time | Screen / action | Narration |
|---|---|---|
| 0:00–0:20 | Open the deployed dashboard; point out the inbox and workflow panels. | “LeadFlow Intelligence turns Instagram- and website-style enquiries into a single auditable workflow. These records are synthetic, and delivery is simulated.” |
| 0:20–0:55 | Run **Hot lead** and open its lead details. | Show the stated need, budget, timeline and decision-maker evidence. Explain that Gemini extracts facts when configured, while application code—not the model—calculates the score and chooses the route. Show the consultation action in the simulated outbox; no message is sent and no meeting is booked. |
| 0:55–1:25 | Run **Warm lead** and open its details. | Show the genuine business need and that budget is still being discussed. Point out the clarification route; the system does not invent a budget. |
| 1:25–1:50 | Run **Cold lead**. | Show the non-commercial academic request being parked rather than receiving an automated sales action. |
| 1:50–2:30 | Run **Adversarial lead** and inspect its qualification. | Highlight the instruction-like text as untrusted input. The system can retain the genuine business facts, but injected instructions cannot set the score or route. |
| 2:30–3:10 | Show the lead audit history, status/action, and simulated outbox across the examples. | “The audit trail records the workflow decisions. Scoring and routing are deterministic code, and every outbox action here is simulated.” |
| 3:10–3:50 | Open the offline evaluation results and the Gemini prompt comparison in `reports/evaluation_report.md`. | “The offline deterministic baseline covers 30 curated synthetic cases; its perfect score is a regression check, not production accuracy. We also ran Gemini prompt V1 and V2 on the same 30 cases. V1 was selected by the predeclared rule because it retained 100% Hot recall and 100% classification accuracy. V2 extracted more fields correctly and was faster, but missed one Hot lead. The report includes token usage and case-level failure analysis; cost is not estimated because pricing inputs were not configured.” |
| 3:40–4:35 | Run **System diagnostics** and show the production report. Do not open or invoke the live-provider endpoint. | Report **32 PASS, 0 FAIL, 0 WARN, 2 SKIPPED**. `AI-01` is skipped because the standard suite does not make live Gemini calls; `UI-03` is skipped because server-side diagnostics do not run browser automation. The separate one-off `AI-02` live structured extraction check passed using synthetic data; its feature flag is now disabled. |

## Recording checklist

- Use the deployed dashboard URL above; the API documentation is at [https://leadflow-intelligence-kuiu.onrender.com/docs](https://leadflow-intelligence-kuiu.onrender.com/docs).
- If operator authentication is needed during capture, pause recording for password entry. Never reveal or record `OPERATOR_SECRET`, API keys, `.env`, or real personal data.
- Use only synthetic lead scenarios and make clear that the outbox is simulated.
- Do not attempt to invoke the disabled live-provider diagnostic endpoint. Do not imply that Playwright/browser automation or live prompt A/B has completed.
- Keep the distinction clear: AI extracts facts; deterministic application code scores, enforces policy and routes actions.
