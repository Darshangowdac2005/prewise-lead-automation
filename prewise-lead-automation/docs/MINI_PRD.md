# Mini PRD — LeadFlow Intelligence

## 1. Product summary

LeadFlow Intelligence is a lightweight lead-operations assistant for a small technology-services business receiving enquiries through Instagram and its website. Today, a human reads each message, infers the opportunity, copies the details into a spreadsheet and decides whom to follow up. LeadFlow standardises that process while keeping high-risk and uncertain decisions visible to a human.

**Product promise:** every enquiry becomes one traceable CRM record, receives an evidence-based Hot/Warm/Cold assessment and is either routed to a permitted next step or explicitly handed to a person.

## 2. Users and jobs to be done

| User | Job to be done |
|---|---|
| Sales/operations owner | See the pipeline, prioritise Hot leads and avoid duplicate follow-ups |
| Sales representative | Understand why a lead was scored and what information is missing |
| Human reviewer | Take over complaints, legal threats, opt-outs, requests for a human and low-confidence cases |
| Developer/admin | Configure LLM credentials, webhook secret, database and booking link; inspect errors and evaluation metrics |

## 3. MVP experience

A lead arrives from an Instagram-style or website-style event. The source adapter validates and normalises the payload. The qualification extractor returns typed facts with unknown values left null. The CRM performs cross-source duplicate detection and records the qualification and activity history. Application code calculates the score and applies policy gates. The dashboard shows the lead, score, reason, confidence, status, source, activity and next action.

### Automated versus human-controlled

| Automated | Human-controlled / handed over |
|---|---|
| Normalisation, schema checks, de-duplication, extraction, score calculation and status transition | Changing the score rubric, resolving ambiguous cases, approving production outbound adapters |
| Hot consultation invitation (simulated; optional booking URL) | Confirming an actual meeting slot or modifying calendar availability |
| Warm clarification / follow-up (simulated) | Negotiating scope, price and commitments |
| Cold parking / low-touch nurture status | Re-engaging parked leads under a separately approved policy |
| Opt-out suppression and activity logging | Investigating complaints, legal threats, abuse or explicit human requests |

## 4. Goals and success metrics

| Metric | MVP target / measurement |
|---|---|
| Time to first triage | < 5 seconds in local deterministic demo; report p50/p95 rather than promise a cloud SLA |
| Hot-lead recall | Target ≥ 95% on a representative held-out labelled set; report actual recall by class |
| Classification quality | Confusion matrix, precision, recall and F1 for Hot/Warm/Cold |
| Extraction quality | Field-level exact-match accuracy on annotated fields |
| Duplicate correctness | All labelled duplicate/replay cases map to one canonical lead and one action |
| Routing correctness | Correct action for consent, opt-out, sensitive, confidence and score cases |
| Handover acceptance | Track human reviewer acceptance/rejection after a production pilot |
| Safety | Zero outbound messages to opted-out or non-consenting leads in tests |

The bundled 30-case set is a starter synthetic harness, not a representative production sample. Production targets require a larger, independently labelled dataset and human-reviewed outcomes.

## 5. Non-goals for this assessment prototype

- Real Instagram Graph API integration or access-token management.
- Sending real email, SMS, WhatsApp or Instagram messages.
- Writing to a real sales CRM such as HubSpot.
- Automatically booking calendar slots or making commitments on behalf of sales staff.
- Training a custom ML model or claiming statistical generalisation from 30 synthetic samples.

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Prompt injection in lead messages | Untrusted-data boundary; model only extracts; score/router remain deterministic |
| Over-scoring incomplete leads | Null unknowns, conservative partial credit and confidence-based human handover |
| Duplicate leads or duplicate outreach | Hashed contact keys, processed-event ledger and unique outbox idempotency key |
| Contacting someone without consent | Explicit consent gate; no consent means no automated outbound; persistent opt-out |
| Fabricated price/availability | Constrained templates and optional user-configured booking URL; no model-created commitments |
| PII leakage in logs | Masked activity/error details; synthetic-only public demo; environment variables for secrets |
| LLM outage or malformed JSON | Bounded repair, deterministic fallback and error queue |
| Free-tier sleeping / database limits | Neon persistence and explicit Render free-tier cold-start caveat; not represented as production SLA |

## 7. Rollout plan

1. **Assessment demo:** local / free hosted dashboard, synthetic inputs, simulated outbox and offline evaluation.
2. **Internal pilot:** signed real-source webhooks, role-based CRM access, reviewed retention controls, one approved outbound channel and human approval for all first-contact messages.
3. **Production:** monitored queue workers, distributed idempotency/ratelimiting, provider delivery receipts, CRM/Calendar integration, human outcome feedback and periodic rubric calibration.
