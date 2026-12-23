from backend.agents.orchestrator import OrchestratorAgent


def make_agent(monkeypatch, escalation):
    agent = OrchestratorAgent()

    monkeypatch.setattr(agent.intake, "investigate", lambda request: {
        "incident_type": "refund",
        "confidence": 0.9,
        "needs_human_review": False,
        "required_evidence": ["order_record"],
    })
    monkeypatch.setattr(
        agent.evidence_intelligence,
        "analyze",
        lambda claims, evidence: {"findings": []},
    )
    monkeypatch.setattr(
        agent.multi_agent_reasoning,
        "run",
        lambda claims, evidence: {
            "mode": "fallback" if escalation else "cloud_multi_agent",
            "status": "ai_unavailable" if escalation else "review_required",
            "escalation_required": escalation,
            "investigator": {"findings": []},
            "adversarial_reviewer": {"reviews": []},
            "disagreements": [],
        },
    )
    monkeypatch.setattr(
        agent.adversarial_verifier,
        "verify",
        lambda claims, evidence: {
            "findings": [],
            "escalation_required": False,
        },
    )
    monkeypatch.setattr(
        agent.challenge, "investigate", lambda case, evidence: {"passed": True}
    )
    monkeypatch.setattr(
        agent.policy, "evaluate", lambda case, facts: {"passed": True}
    )
    return agent


def investigate(agent):
    return agent.investigate(
        {"description": "Damaged laptop refund", "claims": ["Laptop arrived damaged"]},
        case={},
        evidence=[{
            "evidence_id": "order_record",
            "status": "accepted",
            "content": "Laptop order confirmed.",
        }],
        facts={},
    )


def test_ai_fallback_blocks_approval(monkeypatch):
    report = investigate(make_agent(monkeypatch, True))
    assert report["status"] == "escalated"
    assert report["escalation_required"] is True
    assert report["approval_blocked"] is True
    assert report["human_approval_required"] is True


def test_no_escalation_allows_human_decision(monkeypatch):
    report = investigate(make_agent(monkeypatch, False))
    assert report["status"] == "ready_for_human_decision"
    assert report["escalation_required"] is False
    assert report["approval_blocked"] is False
    assert report["human_approval_required"] is True
