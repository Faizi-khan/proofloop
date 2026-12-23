

import pytest


@pytest.fixture
def client():
    from backend.app import app

    app.config["TESTING"] = True
    return app.test_client()

import pytest

from backend.agents.multi_agent_reasoning import MultiAgentReasoningAgent


def sample():
    return (
        ["Payment received 500 rupees"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received 500 rupees"
        }]
    )


def test_two_independent_model_calls(monkeypatch):
    agent = MultiAgentReasoningAgent()
    calls = []

    def fake_call(system, data):
        calls.append((system, data))
        if len(calls) == 1:
            return {
                "findings": [{
                    "claim": "Payment received 500 rupees",
                    "conclusion": "supported",
                    "reasoning": "Matching payment record.",
                    "evidence_ids": ["E1"]
                }]
            }
        return {
            "reviews": [{
                "claim": "Payment received 500 rupees",
                "assessment": "agree",
                "reasoning": "Evidence reference matches.",
                "evidence_ids": ["E1"],
                "challenge": "No clear contradiction found."
            }]
        }

    monkeypatch.setattr(agent, "_call_model", fake_call)
    result = agent.run(*sample())

    assert len(calls) == 2
    assert result["mode"] == "cloud_multi_agent"
    assert result["status"] == "review_required"


def test_reviewer_disagreement_escalates(monkeypatch):
    agent = MultiAgentReasoningAgent()
    calls = iter([
        {"findings": [{
            "claim": "Payment received 500 rupees",
            "conclusion": "supported",
            "reasoning": "Record matches.",
            "evidence_ids": ["E1"]
        }]},
        {"reviews": [{
            "claim": "Payment received 500 rupees",
            "assessment": "challenge",
            "reasoning": "The record may not establish settlement.",
            "evidence_ids": ["E1"],
            "challenge": "Settlement status is unclear."
        }]}
    ])

    monkeypatch.setattr(agent, "_call_model", lambda *args: next(calls))
    result = agent.run(*sample())

    assert result["escalation_required"] is True
    assert len(result["disagreements"]) == 1


def test_unknown_investigator_evidence_id_fails_closed(monkeypatch):
    agent = MultiAgentReasoningAgent()
    monkeypatch.setattr(agent, "_call_model", lambda *args: {
        "findings": [{
            "claim": "Payment received 500 rupees",
            "conclusion": "supported",
            "reasoning": "Invented reference.",
            "evidence_ids": ["UNKNOWN"]
        }]
    })

    result = agent.run(*sample())
    assert result["mode"] == "fallback"
    assert result["escalation_required"] is True


def test_unknown_reviewer_evidence_id_fails_closed(monkeypatch):
    agent = MultiAgentReasoningAgent()
    calls = iter([
        {"findings": [{
            "claim": "Payment received 500 rupees",
            "conclusion": "supported",
            "reasoning": "Record matches.",
            "evidence_ids": ["E1"]
        }]},
        {"reviews": [{
            "claim": "Payment received 500 rupees",
            "assessment": "agree",
            "reasoning": "Unknown source.",
            "evidence_ids": ["UNKNOWN"],
            "challenge": ""
        }]}
    ])

    monkeypatch.setattr(agent, "_call_model", lambda *args: next(calls))
    result = agent.run(*sample())

    assert result["mode"] == "fallback"


def test_missing_api_key_uses_explicit_fallback(monkeypatch):
    agent = MultiAgentReasoningAgent()
    monkeypatch.setattr(agent, "api_key", None)

    result = agent.run(*sample())

    assert result["mode"] == "fallback"
    assert result["status"] == "ai_unavailable"
    assert result["human_approval_required"] is True


def test_invalid_claims_rejected():
    with pytest.raises(ValueError):
        MultiAgentReasoningAgent().run([], [])


def test_invalid_evidence_rejected():
    with pytest.raises(ValueError):
        MultiAgentReasoningAgent().run(
            ["Payment received"], ["invalid"]
        )


def test_duplicate_evidence_ids_rejected():
    with pytest.raises(ValueError):
        MultiAgentReasoningAgent().run(
            ["Payment received"],
            [
                {"id": "E1", "content": "Payment received"},
                {"id": "E1", "content": "Payment received"}
            ]
        )


def test_api_endpoint_available(client):
    response = client.post(
        "/api/v1/ai-reasoning",
        json={
            "claims": ["Payment received 500 rupees"],
            "evidence": [{
                "id": "E1",
                "source": "payment_record",
                "content": "Payment received 500 rupees"
            }]
        }
    )

    assert response.status_code == 200
    assert response.json["mode"] == "fallback"


def test_api_rejects_invalid_input(client):
    response = client.post(
        "/api/v1/ai-reasoning",
        json={"claims": [], "evidence": []}
    )

    assert response.status_code == 400
