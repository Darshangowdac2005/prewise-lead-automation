# One-page lead scoring rubric

**Purpose:** prioritise enquiries for a small technology-services business without allowing an LLM or a lead's self-declared score to control the outcome. The model extracts evidence; application code applies this rubric.

| Signal | Weight | Full credit | Partial / no credit |
|---|---:|---|---|
| Problem clarity | 25 | Specific service need, clear outcome or project | 16 for a vague but real service need; 6/0 when unclear/absent |
| Budget fit | 25 | Stated INR budget ≥ ₹1,00,000 | 15 for ₹50k–₹99,999; 10 for ₹25k–₹49,999; 3 for smaller stated INR budget; 4 when missing or currency is not INR/unknown |
| Timeline / urgency | 20 | ≤14 days | 16 for ≤30 days; 10 for ≤90 days; 4 for >90 days; 8 when unknown |
| Decision authority | 15 | Explicit founder/owner/CEO/CTO/director/head/coordinator authority | 5 when not stated; 0 when explicitly not decision-maker |
| Service fit | 15 | Explicit technology-services need in scope | 7 when unclear; 0 when explicitly out-of-scope |
| **Total** | **100** |  |  |

## Score bands

- **Hot — 80–100:** strong, evidence-backed fit. Route to a consultation invitation, subject to consent, confidence and safety gates.
- **Warm — 40–79:** genuine but incomplete/opportunity still developing. Ask at most one concise clarification covering no more than two missing critical facts, or send a personalised follow-up.
- **Cold — 0–39:** weak, casual, non-commercial or out-of-scope. Park for low-touch nurture; do not send a sales follow-up in this prototype.

## Confidence and guardrails are not score bonuses

Confidence estimates the completeness of evidence across need, budget, timeline, authority and reachable contact. It is not an LLM's self-reported certainty. Low-confidence cases are handed to a human regardless of score. Complaints, legal threats and requests for a human always bypass score routing. Explicit opt-out always suppresses outreach. Missing consent suppresses automated outreach but is not treated as an opt-out. A detected prompt-injection string is recorded as a risk signal only; it cannot add score points or command an action.

## Why this fits a services business

Technology-services work is capacity-constrained and often begins with a scoping call. A clearly defined problem and service fit indicate deliverability; budget and timeline indicate commercial readiness; decision authority helps avoid stalled conversations. The rubric gives budget and problem clarity the largest weights while retaining a human path for uncertainty. Thresholds are explicit and configurable assumptions, not learned probabilities. We prioritise **Hot-lead recall** without discarding quality controls: only evidence-based scores reach the Hot band, and outreach still requires consent and safety checks.
