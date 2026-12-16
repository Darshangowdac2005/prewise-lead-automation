"""Transparent weighted score with confidence calibration and deterministic guardrails."""
from __future__ import annotations

from .schemas import LeadScore, NormalizedLead, Qualification, ScoreResult


def score_lead(lead: NormalizedLead, q: Qualification) -> ScoreResult:
    # The original untrusted message is deliberately not inspected by the scorer.
    # Out-of-scope classification comes from the sanitized, schema-validated extraction.
    out_of_scope = q.service_fit is False

    if out_of_scope:
        problem, budget, timeline, authority, fit = 0, 0, 0, 0, 0
    else:
        problem = 25 if q.need and len(q.need.split()) >= 5 else 16 if q.need else 6
        if q.budget_max is None or q.budget_currency.upper() != "INR":
            # Unknown/non-INR budgets are not silently converted or treated as rupees.
            budget = 4
        elif q.budget_max >= 100_000:
            budget = 25
        elif q.budget_max >= 50_000:
            budget = 15
        elif q.budget_max >= 25_000:
            budget = 10
        else:
            budget = 3
        if q.timeline_days is None:
            timeline = 8
        elif q.timeline_days <= 14:
            timeline = 20
        elif q.timeline_days <= 30:
            timeline = 16
        elif q.timeline_days <= 90:
            timeline = 10
        else:
            timeline = 4
        authority = 15 if q.is_decision_maker is True else 0 if q.is_decision_maker is False else 5
        fit = 15 if q.service_fit is True else 0 if q.service_fit is False else 7

    points = max(0, min(100, problem + budget + timeline + authority + fit))
    # A Hot designation requires a strong evidence-backed score; 80 preserves recall for
    # urgent, budgeted, decision-maker requests without promoting exploratory leads.
    label = LeadScore.HOT if points >= 80 else LeadScore.WARM if points >= 40 else LeadScore.COLD

    # Confidence is about evidence quality, not the model's self-assessed certainty.
    # Explicit non-commercial/casual intent is itself strong evidence for a Cold route.
    if out_of_scope:
        confidence = 0.82 if (lead.email or lead.phone or lead.handle) else 0.70
    else:
        coverage = [bool(q.need), q.budget_max is not None, q.timeline_days is not None,
                    q.is_decision_maker is not None, bool(lead.email or lead.phone)]
        confidence = round(0.25 + (sum(coverage) / len(coverage)) * 0.70, 2)

    signal_map = {
        "problem_clarity": problem, "budget_fit": budget, "timeline": timeline,
        "decision_authority": authority, "service_fit": fit,
        "budget_max_inr": q.budget_max if q.budget_currency.upper() == "INR" else None,
        "budget_currency": q.budget_currency, "timeline_days": q.timeline_days,
        "decision_maker": q.is_decision_maker, "service_fit_detected": q.service_fit,
        "out_of_scope": out_of_scope,
    }
    reasons = [
        f"need clarity {problem}/25", f"budget fit {budget}/25", f"timeline {timeline}/20",
        f"decision authority {authority}/15", f"service fit {fit}/15",
    ]
    reason = f"{label.value} lead ({points}/100): " + "; ".join(reasons) + "."
    requires_human = q.requests_human or q.complaint_or_legal or confidence < 0.50
    return ScoreResult(label=label, points=points, reason=reason, confidence=confidence,
                       signals=signal_map, requires_human=requires_human)
