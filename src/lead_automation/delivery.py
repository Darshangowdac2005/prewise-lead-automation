"""Delivery boundary. The assessment uses a no-network simulated adapter."""
from __future__ import annotations

from typing import Protocol

from .schemas import NormalizedLead


class DeliveryAdapter(Protocol):
    def deliver(self, lead: NormalizedLead, action: str, message: str) -> None: ...


class SimulatedDeliveryAdapter:
    """Treat an outbox message as delivered to a local simulation, never to a real person."""
    def deliver(self, lead: NormalizedLead, action: str, message: str) -> None:
        # No network calls or real outbound messaging occur in this assessment project.
        return None
