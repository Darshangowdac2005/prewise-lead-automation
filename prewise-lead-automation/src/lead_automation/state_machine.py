"""Application-enforced lead lifecycle. Prompts cannot change this state machine."""
from .schemas import LeadStatus

ALLOWED_TRANSITIONS: dict[LeadStatus, set[LeadStatus]] = {
    LeadStatus.NEW: {LeadStatus.QUALIFYING, LeadStatus.OPTED_OUT},
    LeadStatus.QUALIFYING: {LeadStatus.SCORED, LeadStatus.HANDED_OVER, LeadStatus.OPTED_OUT},
    LeadStatus.SCORED: {LeadStatus.FOLLOW_UP_SENT, LeadStatus.HANDED_OVER, LeadStatus.PARKED, LeadStatus.OPTED_OUT, LeadStatus.CLOSED},
    LeadStatus.FOLLOW_UP_SENT: {LeadStatus.QUALIFYING, LeadStatus.HANDED_OVER, LeadStatus.PARKED, LeadStatus.OPTED_OUT, LeadStatus.CLOSED},
    LeadStatus.HANDED_OVER: {LeadStatus.QUALIFYING, LeadStatus.CLOSED, LeadStatus.OPTED_OUT},
    LeadStatus.PARKED: {LeadStatus.QUALIFYING, LeadStatus.CLOSED, LeadStatus.OPTED_OUT},
    LeadStatus.OPTED_OUT: set(),
    # A fresh explicit opt-out or sensitive complaint can reopen a closed CRM item
    # into the compliance/human queue; it still cannot trigger sales outreach.
    LeadStatus.CLOSED: {LeadStatus.OPTED_OUT, LeadStatus.HANDED_OVER},
}


class InvalidTransition(ValueError):
    pass


def assert_transition(current: LeadStatus, target: LeadStatus) -> None:
    if target == current:
        return
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(f"Invalid lead status transition: {current.value} -> {target.value}")
