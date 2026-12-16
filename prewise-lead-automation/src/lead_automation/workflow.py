"""Capture -> Qualify -> Store -> Score -> Act orchestration."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .config import Settings, settings
from .database import Database
from .delivery import DeliveryAdapter, SimulatedDeliveryAdapter
from .qualifier import HeuristicQualifier, Qualifier, build_qualifier
from .schemas import (LeadScore, LeadSource, LeadStatus, NormalizedLead, Qualification,
                      ScoreResult, WebhookEnvelope, WorkflowResult)
from .scoring import score_lead
from .state_machine import assert_transition


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize(envelope: WebhookEnvelope) -> NormalizedLead:
    p = envelope.payload
    # Both source payloads are deliberately simulated; these aliases mirror common webhook shapes.
    name = p.get("name") or p.get("full_name") or p.get("display_name") or p.get("contact_name")
    message = (p.get("message") or p.get("text") or p.get("comment") or p.get("body") or p.get("description") or "").strip()
    email = p.get("email") or p.get("email_address")
    phone = p.get("phone") or p.get("phone_number") or p.get("mobile")
    handle = p.get("handle") or p.get("username") or p.get("instagram_username")
    external_id = p.get("external_id") or p.get("lead_id") or p.get("comment_id") or p.get("id")
    consent = p.get("consent_to_contact", p.get("marketing_consent", p.get("contact_consent", False)))
    return NormalizedLead(
        event_id=envelope.event_id,
        source=envelope.source,
        external_id=str(external_id) if external_id is not None else None,
        name=str(name).strip() if name else None,
        email=str(email).strip().lower() if email else None,
        phone=str(phone) if phone else None,
        handle=str(handle).strip() if handle else None,
        company=str(p.get("company") or p.get("business_name") or "").strip() or None,
        location=str(p.get("location") or p.get("city") or "").strip() or None,
        message=message,
        consent_to_contact=bool(consent),
        received_at=envelope.received_at or _now(),
    )


class LeadWorkflow:
    def __init__(self, db: Database | None = None, qualifier: Qualifier | None = None,
                 config: Settings = settings, delivery_adapter: DeliveryAdapter | None = None):
        self.config = config
        self.db = db or Database(config.database_url)
        self.qualifier = qualifier or build_qualifier(config.llm_mode, config.gemini_api_key, config.gemini_model)
        self.delivery_adapter = delivery_adapter or SimulatedDeliveryAdapter()

    def _transition(self, lead_id: str, current: LeadStatus, target: LeadStatus) -> LeadStatus:
        assert_transition(current, target)
        self.db.update_status(lead_id, target.value)
        self.db.add_activity(lead_id, "status_transition", {"from": current.value, "to": target.value})
        return target

    def _message(self, action: str, lead: NormalizedLead, q: Qualification) -> str:
        first_name = (lead.name or "there").split()[0]
        requirement = (q.need or "your requirement")[:100]
        if action == "hot_consultation_invite":
            if self.config.booking_url:
                return (f"Hi {first_name}, thanks for sharing your requirement about {requirement}. "
                        f"We'd be glad to arrange a consultation. Please choose a suitable slot here: "
                        f"{self.config.booking_url}. No meeting is booked until you confirm a slot.")
            return (f"Hi {first_name}, thanks for sharing your requirement about {requirement}. "
                    "We'd be glad to arrange a consultation on Teams or Google Meet. Please reply with "
                    "two or three suitable time windows; our team will confirm availability. No meeting is booked yet.")
        if action == "clarification":
            missing = set(q.missing_critical_fields)
            questions = []
            if "budget" in missing:
                questions.append("your approximate budget range")
            if "timeline" in missing:
                questions.append("your expected timeline")
            if "decision_maker" in missing:
                questions.append("whether you are the person coordinating the decision")
            if not questions:
                questions.append("a little more detail about the requirement")
            joined = " and ".join(questions[:2])
            return f"Hi {first_name}, thanks for contacting us about {requirement}. Could you share {joined}? This will help our team route your enquiry correctly."
        return (f"Hi {first_name}, thanks for reaching out about {requirement}. "
                "Could you share your expected outcome and preferred next step? Our team will review and follow up.")

    def _human_handover(self, lead_id: str, reason: str) -> tuple[LeadStatus, str, None]:
        self.db.add_activity(lead_id, "human_handover_created", {"reason": reason, "owner": self.config.owner_name})
        return LeadStatus.HANDED_OVER, "human_handover", None

    def _deliver_with_retry(self, lead_id: str, outbox_id: str, lead: NormalizedLead,
                            action: str, message: str) -> bool:
        """Retry delivery a bounded number of times, then let the router hand over."""
        for attempt in range(1, self.config.max_delivery_attempts + 1):
            try:
                self.delivery_adapter.deliver(lead, action, message)
                self.db.mark_outbox_delivery(outbox_id, "simulated_delivered", attempt)
                return True
            except Exception as exc:
                status = "retrying" if attempt < self.config.max_delivery_attempts else "failed"
                self.db.mark_outbox_delivery(outbox_id, status, attempt)
                self.db.add_error("delivery", exc, {"lead_id": lead_id, "outbox_id": outbox_id,
                                                     "attempt": attempt})
                self.db.add_activity(lead_id, "delivery_attempt_failed", {
                    "outbox_id": outbox_id, "attempt": attempt, "will_retry": attempt < self.config.max_delivery_attempts
                })
        return False

    def _route(self, lead_id: str, lead: NormalizedLead, q: Qualification,
               score: ScoreResult, current_status: LeadStatus) -> tuple[LeadStatus, str, str | None]:
        # Compliance/consent rules always run before score-based actions.
        if q.opt_out:
            if current_status != LeadStatus.OPTED_OUT:
                current_status = self._transition(lead_id, current_status, LeadStatus.OPTED_OUT)
            self.db.add_activity(lead_id, "outreach_suppressed", {"reason": "explicit_opt_out"})
            return current_status, "outreach_suppressed", None

        if q.complaint_or_legal or q.requests_human:
            if current_status != LeadStatus.HANDED_OVER:
                current_status = self._transition(lead_id, current_status, LeadStatus.HANDED_OVER)
            status, action, message = self._human_handover(lead_id, "sensitive_case_or_human_requested")
            return status, action, message

        if not lead.consent_to_contact:
            if current_status != LeadStatus.PARKED:
                current_status = self._transition(lead_id, current_status, LeadStatus.PARKED)
            self.db.add_activity(lead_id, "outreach_suppressed", {"reason": "missing_contact_consent"})
            return current_status, "consent_required", None

        if score.confidence < 0.50:
            if current_status != LeadStatus.HANDED_OVER:
                current_status = self._transition(lead_id, current_status, LeadStatus.HANDED_OVER)
            return self._human_handover(lead_id, "low_extraction_confidence")

        record = self.db.get_lead(lead_id) or {}
        followup_count = int(record.get("followup_count", 0))
        if followup_count >= self.config.max_automated_messages:
            if current_status != LeadStatus.HANDED_OVER:
                current_status = self._transition(lead_id, current_status, LeadStatus.HANDED_OVER)
            return self._human_handover(lead_id, "automated_message_limit_reached")

        if score.label == LeadScore.HOT:
            action = "hot_consultation_invite"
        elif score.label == LeadScore.WARM and ("budget" in q.missing_critical_fields or "timeline" in q.missing_critical_fields):
            action = "clarification"
        elif score.label == LeadScore.WARM:
            action = "warm_followup"
        else:
            if current_status != LeadStatus.PARKED:
                current_status = self._transition(lead_id, current_status, LeadStatus.PARKED)
            self.db.add_activity(lead_id, "lead_parked", {"reason": "cold_or_out_of_scope"})
            return current_status, "parked_for_nurture", None

        message = self._message(action, lead, q)
        inserted, outbox_id = self.db.enqueue(lead_id, action, message, f"{lead_id}:{action}")
        if inserted:
            delivered = self._deliver_with_retry(lead_id, outbox_id, lead, action, message)
            if delivered:
                self.db.update_followup_count(lead_id)
                self.db.add_activity(lead_id, "followup_simulated", {"action": action, "outbox_id": outbox_id,
                                                                     "delivery": "simulated", "message_template": action,
                                                                     "attempts": self.config.max_delivery_attempts})
                if current_status != LeadStatus.FOLLOW_UP_SENT:
                    current_status = self._transition(lead_id, current_status, LeadStatus.FOLLOW_UP_SENT)
                return current_status, action, message
            self.db.add_activity(lead_id, "delivery_failed_human_handover", {
                "action": action, "outbox_id": outbox_id, "reason": "delivery_retry_limit_reached"
            })
            if current_status != LeadStatus.HANDED_OVER:
                current_status = self._transition(lead_id, current_status, LeadStatus.HANDED_OVER)
            self.db.add_activity(lead_id, "human_handover_created", {
                "reason": "automated_delivery_failed_after_retries", "owner": self.config.owner_name
            })
            return current_status, "delivery_failed_human_handover", None

        self.db.add_activity(lead_id, "duplicate_action_suppressed", {"action": action, "outbox_id": outbox_id})
        if current_status != LeadStatus.FOLLOW_UP_SENT:
            current_status = self._transition(lead_id, current_status, LeadStatus.FOLLOW_UP_SENT)
        return current_status, action, None

    def process(self, envelope: WebhookEnvelope) -> WorkflowResult:
        replay_lead_id = self.db.get_processed_event(envelope.event_id)
        if replay_lead_id:
            record = self.db.get_lead(replay_lead_id)
            q = Qualification.model_validate(record["qualification"])
            score = ScoreResult(label=record["score_label"], points=record["score_points"],
                                reason=record["score_reason"], confidence=record["confidence"],
                                signals={}, requires_human=False)
            return WorkflowResult(lead_id=replay_lead_id, score=score, status=LeadStatus(record["status"]),
                                  action="idempotent_replay", deduplicated=True,
                                  idempotent_replay=True, qualification=q)

        lead = normalize(envelope)
        try:
            qualification, model_name = self.qualifier.qualify(lead)
            if model_name.endswith(":fallback"):
                self.db.add_error("qualification", RuntimeError("Structured LLM extraction failed; deterministic fallback used."),
                                  {"event_id": envelope.event_id, "model": model_name})
        except Exception as exc:
            self.db.add_error("qualification", exc, {"event_id": envelope.event_id})
            qualification, model_name = HeuristicQualifier().qualify(lead)
        score = score_lead(lead, qualification)
        source_data = lead.model_dump(mode="json")
        score_data = score.model_dump(mode="json")

        # Consent is intentionally conservative: no explicit consent means no outbound message.
        lead_record_status = LeadStatus.NEW
        lead_id, is_duplicate = self.db.save_lead(source_data, qualification.model_dump(mode="json"),
                                                  score_data, lead_record_status.value, self.config.owner_name)
        self.db.add_activity(lead_id, "lead_captured", {"event_id": envelope.event_id, "source": lead.source.value,
                                                         "deduplicated": is_duplicate})
        self.db.add_activity(lead_id, "qualification_completed", {"model": model_name,
                            "prompt_version": getattr(self.qualifier, "prompt_version", "unknown"),
                            "confidence": score.confidence, "score": score.label.value,
                            "score_points": score.points, "injection_attempt": qualification.injection_attempt})

        current_status = LeadStatus.NEW
        if is_duplicate:
            current = self.db.get_lead(lead_id)
            current_status = LeadStatus(current["status"])
            # A cross-source duplicate enriches one CRM record but never replays outbound actions.
            # Compliance signals on the new message still take effect immediately.
            self.db.add_activity(lead_id, "cross_source_duplicate_merged", {"new_source": lead.source.value})
            if qualification.opt_out and current_status != LeadStatus.OPTED_OUT:
                current_status = self._transition(lead_id, current_status, LeadStatus.OPTED_OUT)
                self.db.set_opted_out(lead_id)
                self.db.add_activity(lead_id, "outreach_suppressed", {"reason": "explicit_opt_out_on_duplicate"})
                action = "outreach_suppressed"
            elif (qualification.complaint_or_legal or qualification.requests_human) and current_status != LeadStatus.OPTED_OUT:
                if current_status != LeadStatus.HANDED_OVER:
                    current_status = self._transition(lead_id, current_status, LeadStatus.HANDED_OVER)
                self._human_handover(lead_id, "sensitive_duplicate_or_human_requested")
                action = "human_handover"
            else:
                self.db.add_activity(lead_id, "duplicate_action_suppressed", {"reason": "contact_key_match"})
                action = "duplicate_merged_no_replay"
            self.db.mark_processed_event(envelope.event_id, lead_id)
            return WorkflowResult(lead_id=lead_id, score=score, status=current_status,
                                  action=action, deduplicated=True,
                                  qualification=qualification)

        try:
            current_status = self._transition(lead_id, current_status, LeadStatus.QUALIFYING)
            current_status = self._transition(lead_id, current_status, LeadStatus.SCORED)
            current_status, action, message = self._route(lead_id, lead, qualification, score, current_status)
        except Exception as exc:
            self.db.add_error("routing", exc, {"lead_id": lead_id, "event_id": envelope.event_id})
            # Keep the event unprocessed so a webhook retry can safely resume after the fix.
            raise
        self.db.mark_processed_event(envelope.event_id, lead_id)
        return WorkflowResult(lead_id=lead_id, score=score, status=current_status, action=action,
                              message=message, deduplicated=False, qualification=qualification)
