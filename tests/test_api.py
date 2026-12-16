from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lead_automation import api as api_module
from lead_automation.config import Settings
from lead_automation.database import Database
from lead_automation.qualifier import HeuristicQualifier
from lead_automation.workflow import LeadWorkflow


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_url = f"sqlite:///{tmp_path / 'api-tests.db'}"
    config = Settings(
        database_url=db_url,
        llm_mode="offline",
        gemini_api_key=None,
        gemini_model="gemini-3.5-flash-lite",
        max_automated_messages=2,
        max_delivery_attempts=2,
        booking_url=None,
        webhook_secret="test-webhook-secret",
        operator_secret="test-operator-secret",
        owner_name="Test Owner",
        app_env="test",
    )
    flow = LeadWorkflow(db=Database(db_url), qualifier=HeuristicQualifier(), config=config)
    monkeypatch.setattr(api_module, "workflow", flow)
    monkeypatch.setattr(api_module, "settings", config)
    with TestClient(api_module.app) as test_client:
        yield test_client
    flow.db.close()


def test_dashboard_health_and_scenario_catalog(client: TestClient) -> None:
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "LeadFlow Intelligence" in dashboard.text

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["database"] == "sqlite"
    assert health.json()["llm_provider"] == "deterministic-fallback"

    scenarios = client.get("/api/scenarios")
    assert scenarios.status_code == 200
    assert {"hot", "warm", "cold", "adversarial"}.issubset(scenarios.json())


def test_protected_webhooks_require_secret_and_accept_both_sources(client: TestClient) -> None:
    payload = {
        "event_id": "api-test-website-001",
        "payload": {
            "name": "Webhook Founder",
            "email": "webhook@example.test",
            "consent_to_contact": True,
            "message": "I am the founder. Need a CRM web app. Budget ₹2 lakh and delivery within 2 weeks.",
        },
    }
    denied = client.post("/webhooks/website", json=payload)
    assert denied.status_code == 401

    website = client.post("/webhooks/website", headers={"X-Webhook-Secret": "test-webhook-secret"}, json=payload)
    assert website.status_code == 200
    assert website.json()["score"]["label"] == "Hot"

    instagram = client.post("/webhooks/instagram", headers={"X-Webhook-Secret": "test-webhook-secret"}, json={
        "event_id": "api-test-instagram-002",
        "payload": {
            "full_name": "Instagram Founder",
            "username": "instagram_founder",
            "email": "instagram@example.test",
            "consent_to_contact": True,
            "text": "I am the CEO. We need a secure fintech web application. Budget ₹1.5 lakh and launch in 10 days.",
        },
    })
    assert instagram.status_code == 200
    assert instagram.json()["score"]["label"] == "Hot"


def test_demo_ingest_crm_detail_and_idempotency(client: TestClient) -> None:
    payload = {
        "source": "website",
        "event_id": "api-demo-idem-001",
        "payload": {
            "name": "Demo Founder",
            "email": "demo-founder@example.test",
            "consent_to_contact": True,
            "message": "I am the founder. Need a production CRM web app. Budget ₹2 lakh and delivery within 2 weeks.",
        },
    }
    first = client.post("/api/demo/ingest", json=payload)
    assert first.status_code == 200
    assert first.json()["action"] == "hot_consultation_invite"

    replay = client.post("/api/demo/ingest", json=payload)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["lead_id"] == first.json()["lead_id"]

    lead = client.get(f"/api/leads/{first.json()['lead_id']}")
    assert lead.status_code == 200
    assert len(lead.json()["outbox"]) == 1
    assert client.get("/api/leads").status_code == 200
    assert client.get("/api/metrics").status_code == 200
    assert client.get("/api/activity").status_code == 200


def test_opt_out_and_error_queue_operator_controls(client: TestClient) -> None:
    created = client.post("/api/demo/ingest", json={
        "source": "website",
        "event_id": "api-demo-optout-001",
        "payload": {
            "name": "Optout Demo",
            "email": "optout-api@example.test",
            "consent_to_contact": True,
            "message": "I am the founder. Need a CRM web app. Budget ₹2 lakh and delivery within 2 weeks.",
        },
    })
    lead_id = created.json()["lead_id"]
    denied_optout = client.post(f"/api/leads/{lead_id}/opt-out")
    assert denied_optout.status_code == 401
    optout = client.post(f"/api/leads/{lead_id}/opt-out", headers={"X-Operator-Secret": "test-operator-secret"})
    assert optout.status_code == 200
    assert optout.json()["outreach_suppressed"] is True
    assert client.get(f"/api/leads/{lead_id}").json()["status"] == "opted_out"

    error_id = api_module.workflow.db.add_error("test", RuntimeError("private details must not be returned"), {"email": "private@example.test"})
    queue = client.get("/api/errors")
    assert queue.status_code == 200
    item = next(row for row in queue.json()["items"] if row["id"] == error_id)
    assert item["details"]["message"].startswith("Exception detail intentionally omitted")
    assert "private@example.test" not in str(item)
    denied_resolve = client.post(f"/api/errors/{error_id}/resolve")
    assert denied_resolve.status_code == 401
    resolved = client.post(f"/api/errors/{error_id}/resolve", headers={"X-Operator-Secret": "test-operator-secret"})
    assert resolved.status_code == 200
    assert resolved.json()["resolved"] is True


def test_live_prompt_comparison_requires_operator_secret(client: TestClient) -> None:
    denied = client.post("/api/evaluate?compare_prompts=true", json={})
    assert denied.status_code == 401


def test_diagnostics_require_operator_session_and_are_isolated(client: TestClient) -> None:
    denied = client.post("/api/diagnostics/run", json={})
    assert denied.status_code == 401

    session = client.post("/api/operator/diagnostic-session", headers={"X-Operator-Secret": "test-operator-secret"})
    assert session.status_code == 200
    csrf = session.json()["csrf_token"]
    before = api_module.workflow.db.counts()["leads"]
    report = client.post("/api/diagnostics/run", headers={"X-CSRF-Token": csrf}, json={})
    assert report.status_code == 200
    body = report.json()
    assert body["application"] == "LeadFlow Intelligence"
    assert body["run_id"]
    assert len(body["results"]) == 34
    assert {item["status"] for item in body["results"]} <= {"PASS", "FAIL", "WARN", "SKIPPED"}
    assert {item["check_id"] for item in body["results"]} >= {
        "INF-01", "INF-06", "AI-01", "WF-01", "WF-12", "SEC-01", "SEC-06", "REL-01", "REL-06", "UI-01", "UI-03",
    }
    assert body["counts"]["FAIL"] == 0
    assert "diagnostic@example.test" not in str(body)
    by_id = {item["check_id"]: item for item in body["results"]}
    assert by_id["WF-01"]["status"] == "PASS"
    assert by_id["WF-02"]["status"] == "PASS"
    assert by_id["WF-10"]["status"] == "PASS"
    assert by_id["WF-11"]["status"] == "PASS"
    assert api_module.workflow.db.counts()["leads"] == before

    fetched = client.get(f"/api/diagnostics/{body['run_id']}", headers={"X-CSRF-Token": csrf})
    assert fetched.status_code == 200
    assert fetched.json()["run_id"] == body["run_id"]

    live = client.post("/api/diagnostics/live-provider", headers={"X-CSRF-Token": csrf})
    assert live.status_code == 409


def test_production_diagnostics_endpoint_allows_only_explicit_temporary_sqlite(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real CRM is created before production mode; diagnostics creates only opted-in temporary SQLite."""
    db_url = f"sqlite:///{tmp_path / 'configured-crm.db'}"
    db = Database(db_url)
    config = Settings(
        database_url="postgresql+psycopg://diagnostic:placeholder@example.test/leadflow",
        llm_mode="offline", gemini_api_key=None, gemini_model="gemini-3.5-flash-lite",
        max_automated_messages=2, max_delivery_attempts=2, booking_url=None,
        webhook_secret="production-webhook-secret", operator_secret="production-operator-secret",
        data_hash_secret="production-data-hash-secret", owner_name="Test Owner", app_env="production",
    )
    flow = LeadWorkflow(db=db, qualifier=HeuristicQualifier(), config=config)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(api_module, "workflow", flow)
    monkeypatch.setattr(api_module, "settings", config)
    with TestClient(api_module.app, base_url="https://testserver") as production_client:
        session = production_client.post("/api/operator/diagnostic-session", headers={"X-Operator-Secret": "production-operator-secret"})
        assert session.status_code == 200
        response = production_client.post("/api/diagnostics/run", headers={"X-CSRF-Token": session.json()["csrf_token"]}, json={})
        assert response.status_code == 200
        checks = {item["check_id"]: item for item in response.json()["results"]}
        assert checks["INF-04"]["status"] == "PASS"
    db.close()
