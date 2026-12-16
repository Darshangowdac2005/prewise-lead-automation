"""Portable SQLite/Postgres CRM store with contact-key dedupe and an audit/outbox."""
from __future__ import annotations

import hashlib
import hmac
import os
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean, Column, Float, ForeignKey, Index, Integer, MetaData, String, Table, Text,
    UniqueConstraint, create_engine, delete, func, insert, select, update,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

leads = Table(
    "leads", metadata,
    Column("id", String(36), primary_key=True),
    Column("canonical_key", String(64), nullable=False, unique=True),
    Column("source_names", Text, nullable=False, default="[]"),
    Column("external_id", String(180)),
    Column("name", String(180)),
    Column("email", String(254)),
    Column("phone", String(40)),
    Column("handle", String(120)),
    Column("company", String(180)),
    Column("location", String(180)),
    Column("message", Text, nullable=False),
    Column("consent_to_contact", Boolean, nullable=False, default=False),
    Column("qualification_json", Text, nullable=False),
    Column("score_label", String(12)),
    Column("score_points", Integer),
    Column("score_reason", Text),
    Column("confidence", Float),
    Column("status", String(32), nullable=False),
    Column("owner", String(120)),
    Column("is_opted_out", Boolean, nullable=False, default=False),
    Column("followup_count", Integer, nullable=False, default=0),
    Column("created_at", String(35), nullable=False),
    Column("updated_at", String(35), nullable=False),
    Column("last_activity_at", String(35), nullable=False),
)
Index("idx_leads_status", leads.c.status)
Index("idx_leads_updated", leads.c.updated_at)

contact_keys = Table(
    "contact_keys", metadata,
    Column("key_hash", String(64), primary_key=True),
    Column("lead_id", String(36), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
)
Index("idx_contact_keys_lead", contact_keys.c.lead_id)

activity_history = Table(
    "activity_history", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("lead_id", String(36), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
    Column("event_type", String(80), nullable=False),
    Column("details_json", Text, nullable=False),
    Column("created_at", String(35), nullable=False),
)
Index("idx_activity_lead", activity_history.c.lead_id, activity_history.c.id)

processed_events = Table(
    "processed_events", metadata,
    Column("event_id", String(180), primary_key=True),
    Column("lead_id", String(36), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
    Column("processed_at", String(35), nullable=False),
)

outbox = Table(
    "outbox", metadata,
    Column("id", String(36), primary_key=True),
    Column("lead_id", String(36), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False),
    Column("action", String(80), nullable=False),
    Column("message", Text, nullable=False),
    Column("status", String(32), nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("idempotency_key", String(240), nullable=False, unique=True),
    Column("created_at", String(35), nullable=False),
    Column("delivered_at", String(35)),
)

error_queue = Table(
    "error_queue", metadata,
    Column("id", String(36), primary_key=True),
    Column("component", String(80), nullable=False),
    Column("error_type", String(160), nullable=False),
    Column("details_json", Text, nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("created_at", String(35), nullable=False),
    Column("resolved_at", String(35)),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def privacy_key(value: str) -> str:
    # HMAC prevents a leaked contact-key table from becoming a simple email/phone
    # dictionary. Set DATA_HASH_SECRET to a stable random secret in deployment.
    pepper = (os.getenv("DATA_HASH_SECRET") or os.getenv("WEBHOOK_SECRET")
              or "development-only-change-before-deploy").encode("utf-8")
    return hmac.new(pepper, value.encode("utf-8"), hashlib.sha256).hexdigest()


def _parse_json(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


class Database:
    """Single repository for SQLite in dev and managed Postgres in deployment."""

    def __init__(self, url: str, *, allow_ephemeral: bool = False):
        self.url = url
        # Never silently fall back to Render's ephemeral local filesystem for CRM data.
        # A missing production DATABASE_URL should fail visibly instead of losing leads.
        # Isolated diagnostics must opt in explicitly; ordinary application databases
        # can never bypass this guard by accident.
        is_managed_postgres = url.startswith(
            ("postgres://", "postgresql://", "postgresql+psycopg://")
        )
        is_ephemeral_sqlite = allow_ephemeral and url.startswith("sqlite:///")

        if (
            os.getenv("APP_ENV", "development").lower() == "production"
            and not (is_managed_postgres or is_ephemeral_sqlite)
        ):
            raise ValueError(
                "Production requires DATABASE_URL to point to managed PostgreSQL "
                "(for example Neon); SQLite is only for local development/tests."
            )
        connect_args: dict[str, Any] = {}
        if url.startswith("sqlite:"):
            connect_args = {"check_same_thread": False, "timeout": 15}
            if url in {"sqlite://", "sqlite:///:memory:"}:
                connect_args["check_same_thread"] = False
        elif url.startswith("postgres://"):
            self.url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            self.url = "postgresql+psycopg://" + url[len("postgresql://"):]
        if self.url.startswith("sqlite:///./"):
            Path(self.url.removeprefix("sqlite:///./")).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(
            self.url, future=True, pool_pre_ping=True, connect_args=connect_args,
            pool_size=3 if self.url.startswith("postgresql") else 5,
            max_overflow=2 if self.url.startswith("postgresql") else 10,
        )
        if self.url.startswith("sqlite:"):
            from sqlalchemy import event
            @event.listens_for(self.engine, "connect")
            def _sqlite_pragmas(dbapi_connection, _connection_record):  # noqa: ANN001
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()
        metadata.create_all(self.engine)

    @staticmethod
    def identity_keys(lead: dict[str, Any]) -> list[str]:
        candidates: list[str] = []
        if lead.get("email"):
            candidates.append("email:" + lead["email"].strip().lower())
        if lead.get("phone"):
            digits = "".join(ch for ch in str(lead["phone"]) if ch.isdigit())
            if len(digits) >= 7:
                candidates.append("phone:" + digits)
        if lead.get("handle"):
            candidates.append("handle:" + lead["handle"].strip().lower().lstrip("@"))
        # All keys are retained, allowing a future channel to match via phone even if
        # the original record was first created with email.
        return list(dict.fromkeys(privacy_key(key) for key in candidates))

    @staticmethod
    def canonical_key(lead: dict[str, Any]) -> str:
        keys = Database.identity_keys(lead)
        return keys[0] if keys else privacy_key(f"event:{lead['event_id']}")

    def get_processed_event(self, event_id: str) -> str | None:
        with self.engine.connect() as conn:
            return conn.execute(select(processed_events.c.lead_id).where(processed_events.c.event_id == event_id)).scalar_one_or_none()

    def mark_processed_event(self, event_id: str, lead_id: str) -> None:
        with self.engine.begin() as conn:
            exists = conn.execute(select(processed_events.c.event_id).where(processed_events.c.event_id == event_id)).first()
            if not exists:
                conn.execute(insert(processed_events).values(event_id=event_id, lead_id=lead_id, processed_at=utc_now()))

    def save_lead(self, lead: dict[str, Any], qualification: dict[str, Any], score: dict[str, Any],
                  status: str, owner: str) -> tuple[str, bool]:
        keys = self.identity_keys(lead)
        key = keys[0] if keys else privacy_key(f"event:{lead['event_id']}")
        now = utc_now()
        with self.engine.begin() as conn:
            existing_id = None
            if keys:
                existing_id = conn.execute(
                    select(contact_keys.c.lead_id).where(contact_keys.c.key_hash.in_(keys)).limit(1)
                ).scalar_one_or_none()
            if existing_id:
                row = conn.execute(select(leads).where(leads.c.id == existing_id)).mappings().one()
                sources = set(_parse_json(row["source_names"], []))
                sources.add(lead["source"])
                opted_out = bool(row["is_opted_out"]) or bool(qualification.get("opt_out"))
                if opted_out:
                    qualification["opt_out"] = True
                preserved_status = row["status"]
                conn.execute(update(leads).where(leads.c.id == existing_id).values(
                    source_names=json.dumps(sorted(sources)),
                    external_id=row["external_id"] or lead.get("external_id"),
                    name=row["name"] or lead.get("name"), email=row["email"] or lead.get("email"),
                    phone=row["phone"] or lead.get("phone"), handle=row["handle"] or lead.get("handle"),
                    company=row["company"] or lead.get("company"), location=row["location"] or lead.get("location"),
                    message=lead["message"], consent_to_contact=(bool(row["consent_to_contact"]) or bool(lead.get("consent_to_contact"))) and not opted_out,
                    qualification_json=json.dumps(qualification, ensure_ascii=False), score_label=score["label"],
                    score_points=score["points"], score_reason=score["reason"], confidence=score["confidence"],
                    status=preserved_status, is_opted_out=opted_out, updated_at=now, last_activity_at=now,
                ))
                for contact_key in keys:
                    owner_id = conn.execute(select(contact_keys.c.lead_id).where(contact_keys.c.key_hash == contact_key)).scalar_one_or_none()
                    if not owner_id:
                        conn.execute(insert(contact_keys).values(key_hash=contact_key, lead_id=existing_id))
                return existing_id, True

            lead_id = str(uuid.uuid4())
            conn.execute(insert(leads).values(
                id=lead_id, canonical_key=key, source_names=json.dumps([lead["source"]]),
                external_id=lead.get("external_id"), name=lead.get("name"), email=lead.get("email"),
                phone=lead.get("phone"), handle=lead.get("handle"), company=lead.get("company"),
                location=lead.get("location"), message=lead["message"],
                consent_to_contact=bool(lead.get("consent_to_contact")),
                qualification_json=json.dumps(qualification, ensure_ascii=False),
                score_label=score["label"], score_points=score["points"], score_reason=score["reason"],
                confidence=score["confidence"], status=status, owner=owner,
                is_opted_out=bool(qualification.get("opt_out")), followup_count=0,
                created_at=now, updated_at=now, last_activity_at=now,
            ))
            for contact_key in keys:
                conn.execute(insert(contact_keys).values(key_hash=contact_key, lead_id=lead_id))
            return lead_id, False

    def update_status(self, lead_id: str, status: str) -> None:
        now = utc_now()
        with self.engine.begin() as conn:
            conn.execute(update(leads).where(leads.c.id == lead_id).values(status=status, updated_at=now, last_activity_at=now))

    def update_followup_count(self, lead_id: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(update(leads).where(leads.c.id == lead_id).values(
                followup_count=leads.c.followup_count + 1, updated_at=utc_now()))

    def add_activity(self, lead_id: str, event_type: str, details: dict[str, Any]) -> None:
        # Audit data avoids raw PII. Only metadata and redacted payload fragments are retained.
        safe = dict(details)
        for key in ("email", "phone", "raw_payload", "message", "name"):
            if key in safe:
                safe[key] = "[REDACTED]"
        with self.engine.begin() as conn:
            conn.execute(insert(activity_history).values(
                lead_id=lead_id, event_type=event_type,
                details_json=json.dumps(safe, ensure_ascii=False, default=str), created_at=utc_now(),
            ))

    def enqueue(self, lead_id: str, action: str, message: str, idempotency_key: str) -> tuple[bool, str]:
        existing = None
        with self.engine.begin() as conn:
            existing = conn.execute(select(outbox.c.id).where(outbox.c.idempotency_key == idempotency_key)).scalar_one_or_none()
            if existing:
                return False, existing
            outbox_id = str(uuid.uuid4())
            conn.execute(insert(outbox).values(
                id=outbox_id, lead_id=lead_id, action=action, message=message,
                status="queued", attempts=0, idempotency_key=idempotency_key,
                created_at=utc_now(), delivered_at=None,
            ))
            return True, outbox_id

    def mark_outbox_delivery(self, outbox_id: str, status: str, attempts: int) -> None:
        delivered_at = utc_now() if status == "simulated_delivered" else None
        with self.engine.begin() as conn:
            conn.execute(update(outbox).where(outbox.c.id == outbox_id).values(
                status=status, attempts=attempts, delivered_at=delivered_at,
            ))

    def add_error(self, component: str, error: Exception, details: dict[str, Any] | None = None) -> str:
        error_id = str(uuid.uuid4())
        safe = dict(details or {})
        for key in ("email", "phone", "message", "name", "raw_payload"):
            if key in safe:
                safe[key] = "[REDACTED]"
        # Exception strings can contain request fragments or credentials. Persist the
        # class + a generic marker; details remain discoverable in server-side logs.
        safe["message"] = "Exception detail intentionally omitted to avoid storing secrets or personal data."
        with self.engine.begin() as conn:
            conn.execute(insert(error_queue).values(
                id=error_id, component=component, error_type=type(error).__name__,
                details_json=json.dumps(safe, ensure_ascii=False, default=str), attempts=0,
                created_at=utc_now(), resolved_at=None,
            ))
        return error_id

    def set_opted_out(self, lead_id: str) -> bool:
        with self.engine.begin() as conn:
            row = conn.execute(select(leads.c.qualification_json).where(leads.c.id == lead_id)).first()
            if not row:
                return False
            qualification = _parse_json(row[0], {})
            qualification["opt_out"] = True
            conn.execute(update(leads).where(leads.c.id == lead_id).values(
                status="opted_out", is_opted_out=True, consent_to_contact=False,
                qualification_json=json.dumps(qualification, ensure_ascii=False),
                updated_at=utc_now(), last_activity_at=utc_now(),
            ))
            return True

    def resolve_error(self, error_id: str) -> bool:
        with self.engine.begin() as conn:
            result = conn.execute(update(error_queue).where(error_queue.c.id == error_id).values(resolved_at=utc_now()))
            return result.rowcount > 0

    def get_errors(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(error_queue).order_by(error_queue.c.created_at.desc()).limit(limit)).mappings().all()
            result = [dict(row) for row in rows]
            for row in result:
                row["details"] = _parse_json(row.pop("details_json"), {})
            return result

    def get_lead(self, lead_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(select(leads).where(leads.c.id == lead_id)).mappings().first()
            if not row:
                return None
            result = dict(row)
            result["source_names"] = _parse_json(result["source_names"], [])
            result["qualification"] = _parse_json(result.pop("qualification_json"), {})
            result["is_opted_out"] = bool(result["is_opted_out"])
            result["consent_to_contact"] = bool(result["consent_to_contact"])
            activity = conn.execute(select(activity_history).where(activity_history.c.lead_id == lead_id).order_by(activity_history.c.id)).mappings().all()
            result["activity_history"] = []
            for item in activity:
                entry = dict(item)
                entry["details"] = _parse_json(entry.pop("details_json"), {})
                result["activity_history"].append(entry)
            sends = conn.execute(select(outbox).where(outbox.c.lead_id == lead_id).order_by(outbox.c.created_at)).mappings().all()
            result["outbox"] = [dict(x) for x in sends]
            return result

    def list_leads(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(
                leads.c.id, leads.c.name, leads.c.email, leads.c.company, leads.c.source_names,
                leads.c.score_label, leads.c.score_points, leads.c.confidence, leads.c.status,
                leads.c.updated_at, leads.c.message,
            ).order_by(leads.c.updated_at.desc()).limit(limit)).mappings().all()
            return [dict(row, source_names=_parse_json(row["source_names"], [])) for row in rows]

    def get_activities(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(activity_history).order_by(activity_history.c.id.desc()).limit(limit)).mappings().all()
            items = []
            for row in rows:
                item = dict(row)
                item["details"] = _parse_json(item.pop("details_json"), {})
                items.append(item)
            return items

    def counts(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(leads)).scalar_one()
            hot = conn.execute(select(func.count()).select_from(leads).where(leads.c.score_label == "Hot")).scalar_one()
            warm = conn.execute(select(func.count()).select_from(leads).where(leads.c.score_label == "Warm")).scalar_one()
            cold = conn.execute(select(func.count()).select_from(leads).where(leads.c.score_label == "Cold")).scalar_one()
            handed = conn.execute(select(func.count()).select_from(leads).where(leads.c.status == "handed_over")).scalar_one()
            opted = conn.execute(select(func.count()).select_from(leads).where(leads.c.is_opted_out.is_(True))).scalar_one()
            errors = conn.execute(select(func.count()).select_from(error_queue).where(error_queue.c.resolved_at.is_(None))).scalar_one()
            actions = conn.execute(select(func.count()).select_from(outbox)).scalar_one()
            return {"leads": total, "hot": hot, "warm": warm, "cold": cold,
                    "handovers": handed, "opted_out": opted, "pending_errors": errors,
                    "outbox_actions": actions}

    def close(self) -> None:
        self.engine.dispose()
