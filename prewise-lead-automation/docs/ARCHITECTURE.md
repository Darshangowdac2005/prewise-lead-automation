# Architecture and workflow

## System overview

```mermaid
flowchart TD
    A[Instagram-style webhook] --> N[Source adapter + Pydantic validation]
    B[Website-style webhook] --> N
    C[Dashboard synthetic simulator] --> N
    N --> I{Event already processed?}
    I -- yes --> R[Return previous result]
    I -- no --> D[Contact-key deduplication]
    D --> Q[Qualification extractor]
    Q --> V[Schema validation + bounded repair]
    V --> F[Deterministic fallback if LLM fails]
    Q --> S[Weighted score + evidence confidence]
    V --> S
    S --> G[Policy guardrails + code state machine]
    G --> P{Opt-out / sensitive / consent / confidence gates}
    P -- opt-out --> O[Persist opt-out; suppress outreach]
    P -- complaint or human --> H[Human handover queue]
    P -- no consent --> K[Park; ask only through human review]
    P -- low confidence --> H
    P -- permitted --> T{Score}
    T -- Hot --> TH[Consultation invitation]
    T -- Warm --> TW[Clarification or personalised follow-up]
    T -- Cold --> TC[Park for low-touch nurture]
    TH --> X[Idempotent outbox]
    TW --> X
    TC --> L[Activity history]
    X --> L
    H --> L
    O --> L
    K --> L
    L --> DB[(SQLite / Neon PostgreSQL CRM)]
    Q -. errors .-> EQ[(Error queue)]
    DB -. write / delivery exceptions .-> EQ
    EQ --> OP[Operator resolves / retries outside prototype]
```

## Capture → Qualify → Store → Score → Act

1. **Capture:** two source adapters accept different field names. The adapter maps both into a single `NormalizedLead`. The assessment does not require real Meta/Instagram API access; webhooks replay safe synthetic payloads.
2. **Qualify:** Gemini can extract `need`, budget, timeline, authority, company/location and risk signals into a Pydantic schema. A validation failure triggers one constrained repair attempt. If the LLM is unavailable, malformed or times out, the deterministic extractor is used and a failure is recorded.
3. **Store:** the CRM saves the normalized lead, extracted qualification, weighted score, confidence, status, owner, timestamps and activity. `contact_keys` contains keyed HMAC-SHA-256 digests of email/phone/handle matching values, not raw contact identifiers.
4. **Score:** deterministic 100-point scoring uses need clarity, budget fit, urgency, decision authority and service fit. Unknown evidence receives conservative partial credit. Score label is independent of any instructions contained in the lead message.
5. **Act:** the code router checks opt-out, sensitive request, contact consent, confidence and message limit before score-based routing. Permitted messages are placed in the idempotent outbox. The public demo adapter marks them simulated; no external service is called.

## State machine

```mermaid
stateDiagram-v2
    [*] --> new
    new --> qualifying
    qualifying --> scored
    scored --> follow_up_sent: permitted Hot/Warm action
    scored --> handed_over: sensitive / human / low confidence
    scored --> parked: Cold or missing consent
    follow_up_sent --> handed_over: message limit / operator handover
    follow_up_sent --> opted_out: explicit opt-out
    parked --> opted_out: explicit opt-out
    handed_over --> opted_out: explicit opt-out
    handed_over --> closed: operator closes
    parked --> closed: operator closes
    follow_up_sent --> closed: operator closes
```

Invalid transitions are rejected in `state_machine.py`, not delegated to the model prompt. Opt-out is sticky and suppresses future outreach.

## Data model

| Table | Purpose | Important controls |
|---|---|---|
| `leads` | Canonical CRM record | Unique canonical key, state, score, owner, consent/opt-out flag, timestamps |
| `contact_keys` | Cross-source identity mapping | SHA-256 of normalized email, phone and handle; one key maps to one lead |
| `processed_events` | Webhook idempotency ledger | Event ID is primary key |
| `activity_history` | Audit trail | Model/prompt version, extraction result metadata, score, transitions and actions; PII keys redacted |
| `outbox` | Follow-up action boundary | Unique idempotency key, status and attempt count |
| `error_queue` | Recoverable failures | Component, error class, masked diagnostic details and resolution time |

## Trust boundaries and policy order

- Lead-provided text is untrusted data. Prompts explicitly instruct the extractor not to follow embedded instructions.
- The model has no tools for sending messages, writing CRM state, choosing a score or booking meetings.
- A separate deterministic detector records prompt-injection attempts and enforces opt-out, human-request and complaint signals even if the model omits them.
- Outbound routing checks opt-out first, then sensitive/human requests, then consent, then confidence, then message caps, and only then the score label.
- Unknown facts stay unknown. No prices, commitments, calendar availability or successful booking are fabricated.
- Public demo endpoints are for synthetic data only. External channel webhooks support a shared secret and should be placed behind HTTPS.

## Reliability and recovery

| Failure | Behavior |
|---|---|
| LLM unavailable/timeout | Fall back to deterministic extraction; add an error-queue item |
| Malformed structured output | One schema-constrained repair attempt; fallback if still invalid |
| CRM write/routing exception | Return an error so the source can retry; do not mark event processed before successful completion |
| Replayed webhook | Return the previously processed lead result; no new outbox item |
| Cross-channel duplicate | Merge source/contact facts into one lead; do not replay automated action |
| Duplicate follow-up action | Unique outbox idempotency key suppresses duplicate |
| Simulated delivery fails | Retry the same outbox item up to `MAX_DELIVERY_ATTEMPTS`; after exhaustion mark it failed and hand over to a human |
| No consent | Suppress outbound action and park; do not silently convert to opt-out |
| Opt-out | Persist opt-out and disable contact permission |
| Complaint / legal threat / human request | Human handover immediately |

## Latency and scalability notes

The included offline harness reports processing latency for the local SQLite deterministic path. It is not a cloud latency promise. Live Gemini latency and tokens are reported separately when prompt comparison is run with an API key. The initial SQLite/Neon schema is intentionally small and indexed on status, activity and contact keys. A production deployment should use an external queue, background workers, signed webhooks, row-level access controls and stronger distributed rate limiting.
