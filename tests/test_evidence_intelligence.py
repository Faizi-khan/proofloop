import json
from unittest.mock import Mock

import pytest

from backend.agents.evidence_intelligence import (
    EvidenceIntelligenceAgent
)


def test_local_analysis_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    agent = EvidenceIntelligenceAgent()

    result = agent.analyze(
        ["The customer paid 500 rupees"],
        [{
            "id": "E1",
            "content": "Payment received: 500 rupees",
            "source": "payment_record"
        }]
    )

    assert result["analysis_mode"] == "local"
    assert result["findings"][0]["status"] == "potentially_supported"
    assert "E1" in result["findings"][0]["matching_evidence_ids"]


def test_unsupported_claim_is_flagged(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = EvidenceIntelligenceAgent().analyze(
        ["Customer received a replacement laptop"],
        [{"id": "E1", "content": "Payment was received"}]
    )

    assert result["findings"][0]["status"] == "unsupported"


def test_empty_claims_rejected():
    with pytest.raises(ValueError):
        EvidenceIntelligenceAgent().analyze([], [])


def test_invalid_evidence_rejected():
    with pytest.raises(ValueError):
        EvidenceIntelligenceAgent().analyze(["A claim"], ["bad"])


def test_too_many_claims_rejected():
    with pytest.raises(ValueError):
        EvidenceIntelligenceAgent().analyze(["claim"] * 31, [])


def test_cloud_response_is_validated(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    agent = EvidenceIntelligenceAgent()

    response = Mock()
    response.json.return_value = {
        "choices": [{
            "message": {
                "content": json.dumps({
                    "findings": [{
                        "claim": "Customer paid",
                        "status": "supported",
                        "matching_evidence_ids": ["E1"],
                        "reason": "Payment record supports claim"
                    }],
                    "contradictions": [],
                    "limitations": []
                })
            }
        }]
    }
    response.raise_for_status = Mock()

    client = Mock()
    client.post.return_value = response

    class FakeClient:
        def __enter__(self):
            return client

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(
        "backend.agents.evidence_intelligence.httpx.Client",
        lambda **kwargs: FakeClient()
    )

    result = agent.analyze(
        ["Customer paid"],
        [{"id": "E1", "content": "Payment received"}]
    )

    assert result["analysis_mode"] == "llm"
    assert result["findings"][0]["status"] == "supported"


def test_unknown_evidence_reference_rejected(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    agent = EvidenceIntelligenceAgent()

    agent._llm_analysis = lambda claims, evidence: {
        "findings": [{
            "claim": claims[0],
            "status": "supported",
            "matching_evidence_ids": ["UNKNOWN"],
            "reason": "Test"
        }],
        "contradictions": [],
        "limitations": []
    }

    result = agent.analyze(
        ["Customer paid"],
        [{"id": "E1", "content": "Payment received"}]
    )

    assert result["analysis_mode"] == "local_fallback"
    assert result["llm_error"] == "ValueError"


def test_api_failure_uses_local_fallback(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    agent = EvidenceIntelligenceAgent()
    agent._llm_analysis = Mock(side_effect=RuntimeError("offline"))

    result = agent.analyze(
        ["Payment received"],
        [{"id": "E1", "content": "Payment received"}]
    )

    assert result["analysis_mode"] == "local_fallback"
    assert result["findings"]
