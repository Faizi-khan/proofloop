import pytest
from backend.agents.traceability import TraceabilityAgent


def test_evidence_mapping():
    result = TraceabilityAgent().build({"intelligence": {
        "investigator_findings": [{
            "claim": "Payment completed",
            "conclusion": "supported",
            "evidence_ids": ["E1"]
        }]
    }})
    assert result["claims"][0]["evidence_ids"] == ["E1"]
    assert result["human_review_required"] is True


def test_disagreement_escalates():
    result = TraceabilityAgent().build({"intelligence": {
        "investigator_findings": [
            {"claim": "Payment", "conclusion": "supported"}
        ],
        "verifier_findings": [
            {"claim": "Payment", "status": "contradicted"}
        ]
    }})
    assert result["escalation_required"] is True


def test_missing_evidence_explained():
    result = TraceabilityAgent().build({"intelligence": {
        "investigator_findings": [
            {"claim": "Refund", "conclusion": "supported"}
        ]
    }})
    assert any(
        "No linked evidence" in item
        for item in result["claims"][0]["explanation"]
    )


def test_empty_report():
    assert TraceabilityAgent().build({})["claims"] == []


def test_invalid_report():
    with pytest.raises(ValueError):
        TraceabilityAgent().build(None)


def test_traceability_reads_orchestrator_stage_details():
    report = {
        "status": "ready_for_human_decision",
        "stages": [{
            "stage": "evidence_intelligence",
            "status": "analysed",
            "details": {
                "findings": [{
                    "claim": "Order was delivered",
                    "status": "supported",
                    "evidence_ids": ["E1"]
                }]
            }
        }]
    }

    result = TraceabilityAgent().build(report)
    assert result["claims"][0]["claim"] == "Order was delivered"
    assert result["claims"][0]["evidence_ids"] == ["E1"]


def test_traceability_marks_missing_verifier():
    result = TraceabilityAgent().build({
        "stages": [{
            "stage": "evidence_intelligence",
            "details": {
                "claims": [{
                    "claim": "Refund",
                    "conclusion": "supported"
                }]
            }
        }]
    })

    assert "No independent verifier finding recorded." in (
        result["claims"][0]["explanation"]
    )


def test_traceability_maps_matching_evidence_ids():
    result = TraceabilityAgent().build({
        "stages": [{
            "stage": "evidence_intelligence",
            "status": "analysed",
            "details": {
                "findings": [{
                    "claim": "The laptop arrived damaged",
                    "status": "potentially_supported",
                    "matching_evidence_ids": ["delivery_status"]
                }]
            }
        }]
    })

    assert result["claims"][0]["evidence_ids"] == ["delivery_status"]


def test_evidence_intelligence_preserves_submitted_evidence_id():
    from backend.agents.evidence_intelligence import EvidenceIntelligenceAgent

    agent = EvidenceIntelligenceAgent()
    agent.api_key = None

    result = agent.analyze(
        ["The customer received a damaged laptop."],
        [{
            "evidence_id": "delivery_status",
            "content": "The customer received a damaged laptop."
        }]
    )

    assert result["findings"][0]["matching_evidence_ids"] == [
        "delivery_status"
    ]
