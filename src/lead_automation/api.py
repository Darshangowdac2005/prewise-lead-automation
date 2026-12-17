"""FastAPI public interface and demo dashboard entry point."""
from __future__ import annotations

import json
import os
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from threading import Lock
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
import httpx

from .config import settings
from .database import Database
from .diagnostics import DiagnosticsService
from .evaluation import run_evaluation
from .schemas import WebhookEnvelope
from .workflow import LeadWorkflow

BASE_DIR = Path(__file__).resolve().parents[2]
STATIC_DIR = BASE_DIR / "static"
app = FastAPI(
    title="Prewise | Agentic Lead Automation",
    version="1.0.0",
    description="Capture → Qualify → Store → Score → Act with policy guardrails enforced in code.",
    docs_url="/docs",
    redoc_url=None,
)
workflow = LeadWorkflow(Database(settings.database_url))
_demo_requests: dict[str, deque[float]] = defaultdict(deque)
_demo_rate_lock = Lock()
_diagnostics_lock = Lock()
_diagnostics_running = False
_diagnostics_requests: dict[str, deque[float]] = defaultdict(deque)
_diagnostic_reports: dict[str, dict[str, Any]] = {}
DEMO_RATE_LIMIT = 12
DEMO_RATE_WINDOW_SECONDS = 60
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "database": "postgres" if workflow.db.url.startswith("postgres") else "sqlite",
        "llm_provider": "gemini" if getattr(workflow.qualifier, "model_name", "") != "deterministic-fallback" else "deterministic-fallback",
        "llm_model": getattr(workflow.qualifier, "model_name", "unknown"),
        "version": app.version,
        "operator_actions_protected": bool(settings.operator_secret) or settings.app_env.lower() == "production",
    }


def _check_webhook_secret(secret: str | None) -> None:
    if settings.webhook_secret and not secrets.compare_digest(secret or "", settings.webhook_secret):
        raise HTTPException(status_code=401, detail="A valid X-Webhook-Secret header is required.")


def _check_operator_secret(secret: str | None) -> None:
    """Protect operator writes and quota-consuming live evaluation in production."""
    if settings.operator_secret:
        if not secrets.compare_digest(secret or "", settings.operator_secret):
            raise HTTPException(status_code=401, detail="A valid X-Operator-Secret header is required.")
    elif settings.app_env.lower() == "production":
        raise HTTPException(status_code=503, detail="Operator actions are disabled until OPERATOR_SECRET is configured.")


def _session_signature(payload: str) -> str:
    secret = settings.operator_secret or "development-diagnostics-session"
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _require_diagnostics_session(request: Request, csrf_token: str | None) -> None:
    """Require signed HttpOnly session + double-submit CSRF in production.

    In development without an OPERATOR_SECRET the synthetic local diagnostics remain
    usable. Production never takes this branch.
    """
    if settings.app_env.lower() != "production" and not settings.operator_secret:
        return
    session = request.cookies.get("leadflow_operator_session", "")
    csrf_cookie = request.cookies.get("leadflow_diagnostics_csrf", "")
    try:
        issued, nonce, signature = session.split(".", 2)
        valid_age = time.time() - int(issued) < 3600
    except (TypeError, ValueError):
        valid_age = False
        issued = nonce = signature = ""
    valid_signature = secrets.compare_digest(signature, _session_signature(f"{issued}.{nonce}")) if signature else False
    valid_csrf = bool(csrf_token and csrf_cookie and secrets.compare_digest(csrf_token, csrf_cookie))
    if not (valid_age and valid_signature and valid_csrf):
        raise HTTPException(status_code=401, detail="A valid operator diagnostic session and CSRF token are required.")


def _diagnostics_rate_limit(request: Request) -> None:
    client_key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _diagnostics_lock:
        recent = _diagnostics_requests[client_key]
        while recent and now - recent[0] > settings.diagnostics_rate_window_seconds:
            recent.popleft()
        if len(recent) >= settings.diagnostics_rate_limit:
            raise HTTPException(status_code=429, detail="Diagnostic run limit reached. Try again later.")
        recent.append(now)


def _process(raw: dict[str, Any]) -> dict[str, Any]:
    try:
        envelope = WebhookEnvelope.model_validate(raw)
        result = workflow.process(envelope)
        return result.model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False)) from exc
    except Exception as exc:
        try:
            workflow.db.add_error("workflow", exc, {"event_id": str(raw.get("event_id", "unknown"))})
        except Exception:
            # Preserve the original failure response when the database itself is unavailable.
            pass
        raise HTTPException(status_code=500, detail="Workflow failed. The event was not marked complete; retry safely.") from exc


@app.post("/webhooks/instagram")
def instagram_webhook(payload: dict[str, Any], x_webhook_secret: str | None = Header(default=None)) -> dict[str, Any]:
    _check_webhook_secret(x_webhook_secret)
    return _process({**payload, "source": "instagram"})


@app.post("/webhooks/website")
def website_webhook(payload: dict[str, Any], x_webhook_secret: str | None = Header(default=None)) -> dict[str, Any]:
    _check_webhook_secret(x_webhook_secret)
    return _process({**payload, "source": "website"})


@app.post("/api/demo/ingest")
def demo_ingest(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Rate-limited public sandbox endpoint for synthetic demos; real channels use protected webhooks."""
    client_key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _demo_rate_lock:
        recent = _demo_requests[client_key]
        while recent and now - recent[0] > DEMO_RATE_WINDOW_SECONDS:
            recent.popleft()
        if len(recent) >= DEMO_RATE_LIMIT:
            raise HTTPException(status_code=429, detail="Demo limit reached. Try again in one minute.")
        recent.append(now)
    source = payload.get("source")
    if source not in {"instagram", "website"}:
        raise HTTPException(status_code=422, detail="source must be instagram or website")
    if not payload.get("event_id"):
        raise HTTPException(status_code=422, detail="event_id is required")
    if not isinstance(payload.get("payload"), dict):
        raise HTTPException(status_code=422, detail="payload object is required")
    return _process(payload)


@app.get("/api/metrics")
def metrics() -> dict[str, Any]:
    counts = workflow.db.counts()
    return {
        **counts,
        "hot_share": round((counts["hot"] / counts["leads"] * 100), 1) if counts["leads"] else 0,
        "llm_provider": "gemini" if getattr(workflow.qualifier, "model_name", "") != "deterministic-fallback" else "deterministic-fallback",
        "database": "postgres" if workflow.db.url.startswith("postgres") else "sqlite",
    }


@app.get("/api/leads")
def list_leads(limit: int = 100, score: str | None = None, status: str | None = None) -> dict[str, Any]:
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 500")
    items = workflow.db.list_leads(limit)
    if score:
        items = [item for item in items if item.get("score_label", "").lower() == score.lower()]
    if status:
        items = [item for item in items if item.get("status") == status]
    return {"items": items, "counts": workflow.db.counts()}


@app.get("/api/leads/{lead_id}")
def get_lead(lead_id: str) -> dict[str, Any]:
    record = workflow.db.get_lead(lead_id)
    if not record:
        raise HTTPException(status_code=404, detail="Lead not found")
    return record


@app.get("/api/activity")
def activity(limit: int = 60) -> dict[str, Any]:
    return {"items": workflow.db.get_activities(max(1, min(limit, 200)))}


@app.get("/api/errors")
def errors(limit: int = 50) -> dict[str, Any]:
    return {"items": workflow.db.get_errors(max(1, min(limit, 100)))}


@app.post("/api/errors/{error_id}/resolve")
def resolve_error(error_id: str, x_operator_secret: str | None = Header(default=None)) -> dict[str, Any]:
    _check_operator_secret(x_operator_secret)
    if not workflow.db.resolve_error(error_id):
        raise HTTPException(status_code=404, detail="Error not found")
    return {"resolved": True, "error_id": error_id}


@app.post("/api/leads/{lead_id}/opt-out")
def opt_out(lead_id: str, x_operator_secret: str | None = Header(default=None)) -> dict[str, Any]:
    _check_operator_secret(x_operator_secret)
    record = workflow.db.get_lead(lead_id)
    if not record:
        raise HTTPException(status_code=404, detail="Lead not found")
    if record["status"] != "opted_out":
        from .schemas import LeadStatus
        from .state_machine import assert_transition
        current = LeadStatus(record["status"])
        assert_transition(current, LeadStatus.OPTED_OUT)
        workflow.db.set_opted_out(lead_id)
        workflow.db.add_activity(lead_id, "manual_opt_out", {"actor": "demo_operator"})
    return {"lead_id": lead_id, "status": "opted_out", "outreach_suppressed": True}


@app.post("/api/evaluate")
def evaluate(
    compare_prompts: bool = False,
    x_operator_secret: str | None = Header(default=None),
    x_prompt_ab_token: str | None = Header(default=None),
) -> dict[str, Any]:
    if compare_prompts:
        temporary_token = os.getenv("LEADFLOW_PROMPT_AB_TEMP_TOKEN", "")
        try:
            temporary_expiry = int(os.getenv("LEADFLOW_PROMPT_AB_TEMP_TOKEN_EXPIRES", "0"))
        except ValueError:
            temporary_expiry = 0
        temporary_token_valid = bool(
            temporary_token
            and time.time() < temporary_expiry
            and x_prompt_ab_token
            and secrets.compare_digest(x_prompt_ab_token, temporary_token)
        )
        if not temporary_token_valid:
            _check_operator_secret(x_operator_secret)
    try:
        return run_evaluation(compare_prompts=compare_prompts)
    except Exception as exc:
        import traceback
        frames = traceback.extract_tb(exc.__traceback__)
        print(
            "EVALUATION_DEBUG:",
            json.dumps({
                "error_type": type(exc).__name__,
                "frames": [
                    {"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
                    for frame in frames
                ],
            }),
            flush=True,
        )
        workflow.db.add_error("evaluation", exc, {})
        raise HTTPException(status_code=500, detail="Evaluation run failed. See error queue.") from exc


@app.post("/api/operator/diagnostic-session")
def create_diagnostic_session(response: Response, x_operator_secret: str | None = Header(default=None)) -> dict[str, Any]:
    """Mint a short-lived, signed operator session without exposing the secret to UI code."""
    _check_operator_secret(x_operator_secret)
    if not settings.operator_secret:
        raise HTTPException(status_code=409, detail="Local diagnostics do not need an operator session.")
    issued = str(int(time.time()))
    nonce = secrets.token_urlsafe(24)
    session = f"{issued}.{nonce}.{_session_signature(f'{issued}.{nonce}')}"
    csrf = secrets.token_urlsafe(24)
    secure = settings.app_env.lower() == "production"
    response.set_cookie("leadflow_operator_session", session, max_age=3600, httponly=True,
                        secure=secure, samesite="strict", path="/")
    response.set_cookie("leadflow_diagnostics_csrf", csrf, max_age=3600, httponly=False,
                        secure=secure, samesite="strict", path="/")
    return {"status": "operator_session_created", "expires_in_seconds": 3600, "csrf_token": csrf}


@app.post("/api/diagnostics/run")
def run_diagnostics(request: Request, x_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    global _diagnostics_running
    _require_diagnostics_session(request, x_csrf_token)
    _diagnostics_rate_limit(request)
    with _diagnostics_lock:
        if _diagnostics_running:
            raise HTTPException(status_code=409, detail="A diagnostic run is already in progress.")
        _diagnostics_running = True
    try:
        report = DiagnosticsService(settings, app.version, BASE_DIR, configured_db=workflow.db).run()
        with _diagnostics_lock:
            _diagnostic_reports[report["run_id"]] = report
            # Keep only a small in-memory history. Reports contain no raw PII.
            while len(_diagnostic_reports) > 5:
                _diagnostic_reports.pop(next(iter(_diagnostic_reports)))
        return report
    except Exception as exc:
        try:
            workflow.db.add_error("diagnostics", exc, {})
        except Exception:
            pass
        raise HTTPException(status_code=500, detail="Diagnostics failed to complete. Review the error queue.") from exc
    finally:
        with _diagnostics_lock:
            _diagnostics_running = False


@app.get("/api/diagnostics/{run_id}")
def get_diagnostic_report(run_id: str, request: Request, x_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    _require_diagnostics_session(request, x_csrf_token)
    report = _diagnostic_reports.get(run_id)
    if not report:
        raise HTTPException(status_code=404, detail="Diagnostic report not found in this application instance.")
    return report


@app.post("/api/diagnostics/live-provider")
def run_live_provider_diagnostic(request: Request, x_csrf_token: str | None = Header(default=None)) -> dict[str, Any]:
    """Explicit, protected, opt-in live Gemini check; ordinary diagnostics never call it."""
    _require_diagnostics_session(request, x_csrf_token)
    _diagnostics_rate_limit(request)
    if not settings.diagnostics_live_provider_test_enabled:
        raise HTTPException(status_code=409, detail="Set DIAGNOSTICS_LIVE_PROVIDER_TEST_ENABLED=true before running a live provider diagnostic.")
    return DiagnosticsService(settings, app.version, BASE_DIR, configured_db=workflow.db).run_live_provider_check()


@app.get("/api/demo/elevenlabs-voices", include_in_schema=False)
def temporary_elevenlabs_voice_list(x_demo_token: str | None = Header(default=None)) -> JSONResponse:
    """List free-tier default and account-owned voices for the temporary demo workflow."""
    expected_token = os.getenv("ELEVENLABS_DEMO_TOKEN", "")
    if not expected_token or not secrets.compare_digest(x_demo_token or "", expected_token):
        raise HTTPException(status_code=404, detail="Not found")
    api_key = os.getenv("ELEVENLABS_API_KEY", "")
    if not api_key:
        raise HTTPException(status_code=503, detail="ElevenLabs is not configured.")
    headers = {"xi-api-key": api_key}
    try:
        personal = httpx.get("https://api.elevenlabs.io/v2/voices", params={"voice_type": "personal", "page_size": 100}, headers=headers, timeout=httpx.Timeout(45.0))
        defaults = httpx.get("https://api.elevenlabs.io/v2/voices", params={"voice_type": "default", "page_size": 100}, headers=headers, timeout=httpx.Timeout(45.0))
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="ElevenLabs voice-list request failed.") from exc
    if personal.status_code >= 400 or defaults.status_code >= 400:
        return JSONResponse(content={"error": "ElevenLabs voice-list request failed", "status": max(personal.status_code, defaults.status_code)}, status_code=502)
    own = personal.json().get("voices", [])
    default = defaults.json().get("voices", [])
    safe = lambda v: {"voice_id": v.get("voice_id"), "name": v.get("name"), "category": v.get("category"), "is_owner": v.get("is_owner"), "available_for_tiers": v.get("available_for_tiers"), "labels": v.get("labels", {})}
    return JSONResponse(content={
        "owned_voices": [safe(v) for v in own if v.get("is_owner") is True],
        "default_voices": [safe(v) for v in default],
    }, headers={"Cache-Control": "no-store"})


@app.post("/api/demo/elevenlabs-voiceover", include_in_schema=False)
def temporary_elevenlabs_voiceover(payload: dict[str, Any], x_demo_token: str | None = Header(default=None)) -> JSONResponse:
    """Short-lived, token-protected ElevenLabs narration helper; removed after demo render."""
    expected_token = os.getenv("ELEVENLABS_DEMO_TOKEN", "")
    if not expected_token or not secrets.compare_digest(x_demo_token or "", expected_token):
        raise HTTPException(status_code=404, detail="Not found")
    api_key = os.getenv("ELEVENLABS_API_KEY", "")
    if not api_key:
        raise HTTPException(status_code=503, detail="ElevenLabs is not configured.")
    voice_id = payload.get("voice_id", "21m00Tcm4TlvDq8ikWAM")
    if not isinstance(voice_id, str) or not voice_id.strip() or len(voice_id) > 128:
        raise HTTPException(status_code=422, detail="voice_id must be a non-empty string.")
    text = payload.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 9000:
        raise HTTPException(status_code=422, detail="text must contain 1 to 9000 characters.")
    # Use ElevenLabs' stock Rachel voice and character-timed output to sync narration to the capture.
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
    try:
        result = httpx.post(
            url,
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            json={
                "text": text,
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": 0.48,
                    "similarity_boost": 0.82,
                    "style": 0.22,
                    "use_speaker_boost": True,
                },
            },
            timeout=httpx.Timeout(180.0),
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="ElevenLabs request could not be completed.") from exc
    if result.status_code >= 400:
        try:
            provider_error = result.json().get("detail", {})
            if isinstance(provider_error, dict):
                safe_error = {
                    "status": provider_error.get("status", "provider_error"),
                    "message": provider_error.get("message", "Request rejected."),
                }
            else:
                safe_error = {"status": "provider_error", "message": "Request rejected."}
        except (ValueError, AttributeError):
            safe_error = {"status": "provider_error", "message": "Request rejected."}
        return JSONResponse(
            content={"error": "ElevenLabs request failed", "provider_error": safe_error},
            status_code=502,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(content=result.json(), headers={"Cache-Control": "no-store"})


@app.get("/api/scenarios")
def scenarios() -> dict[str, Any]:
    scenarios_path = BASE_DIR / "data" / "demo_scenarios.json"
    return json.loads(scenarios_path.read_text(encoding="utf-8"))


@app.get("/api/openapi.json", include_in_schema=False)
def openapi_json() -> JSONResponse:
    return JSONResponse(app.openapi())
