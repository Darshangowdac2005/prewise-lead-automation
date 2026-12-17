from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import Mock

from google import genai

from lead_automation.qualifier import GeminiQualifier
from lead_automation.schemas import LeadSource, NormalizedLead, Qualification


def test_gemini_qualifier_uses_json_schema_and_parses_valid_output(
    monkeypatch,
) -> None:
    response_text = json.dumps({
        "need": "A CRM dashboard",
        "budget_max": 200000,
        "budget_currency": "INR",
        "timeline_days": 30,
        "is_decision_maker": True,
        "service_fit": True,
        "intent_summary": "Needs a CRM dashboard.",
    })
    generate_content = Mock(return_value=SimpleNamespace(text=response_text, usage_metadata=None))
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    client_factory = Mock(return_value=client)
    monkeypatch.setattr(genai, "Client", client_factory)

    qualifier = GeminiQualifier(api_key="test-api-key", model="test-model")
    lead = NormalizedLead(
        event_id="test-gemini-schema",
        source=LeadSource.WEBSITE,
        message="We need a CRM dashboard.",
        consent_to_contact=True,
        received_at="2026-12-17T00:00:00+00:00",
    )

    result, model_name = qualifier.qualify(lead)

    client_factory.assert_called_once_with(api_key="test-api-key")
    generate_content.assert_called_once()
    config = generate_content.call_args.kwargs["config"]
    assert config.response_json_schema == Qualification.model_json_schema()
    assert config.response_schema is None
    assert result == Qualification.model_validate_json(response_text)
    assert model_name == "test-model"
    assert not model_name.endswith(":fallback")
