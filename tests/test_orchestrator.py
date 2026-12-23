from unittest.mock import Mock

from backend.agents.orchestrator import OrchestratorAgent


def make_agent(challenge=True, policy=True):
    agent = OrchestratorAgent()
    agent.intake = Mock()
    agent.challenge = Mock()
    agent.policy = Mock()

    agent.intake.investigate.return_value = {"category": "refund"}
    agent.challenge.investigate.return_value = {"passed": challenge}
    agent.policy.evaluate.return_value = {"passed": policy}
    return agent


def test_intake_without_case_stops():
    result = make_agent().investigate({"description": "Refund"})
    assert result["status"] == "awaiting_case"


def test_challenge_block_stops_policy():
    agent = make_agent(challenge=False)
    result = agent.investigate(
        {"description": "Refund"}, {"case_id": "1"}, []
    )
    assert result["status"] == "blocked"
    agent.policy.evaluate.assert_not_called()


def test_policy_block_stops():
    result = make_agent(policy=False).investigate(
        {"description": "Refund"}, {"case_id": "1"}, []
    )
    assert result["status"] == "blocked"


def test_success_requires_human_decision():
    result = make_agent().investigate(
        {"description": "Refund"}, {"case_id": "1"}, [], {}
    )
    assert result["status"] == ("escalated" if result["escalation_required"] else "ready_for_human_decision")
    assert result["human_approval_required"] is True


def test_stage_error_is_captured():
    agent = make_agent()
    agent.intake.investigate.side_effect = ValueError("Invalid request")
    result = agent.investigate({"description": "Refund"})
    assert result["status"] == "error"


def test_evidence_intelligence_stage_is_present():
    agent = make_agent()
    result = agent.investigate(
        {
            "description": "Customer payment was received",
            "claims": ["Customer payment was received"]
        },
        {"case_id": "1"},
        [{"id": "E1", "content": "Payment received"}],
        {}
    )

    names = [stage["stage"] for stage in result["stages"]]
    assert "evidence_intelligence" in names


def test_evidence_intelligence_does_not_override_challenge():
    agent = make_agent(challenge=False)
    result = agent.investigate(
        {"description": "Payment received"},
        {"case_id": "1"},
        [{"id": "E1", "content": "Payment received"}]
    )

    assert result["status"] == "blocked"
    assert agent.policy.evaluate.called is False


def test_missing_evidence_skips_intelligence():
    result = make_agent().investigate(
        {"description": "Customer complaint"},
        {"case_id": "1"},
        []
    )

    stage = next(
        item for item in result["stages"]
        if item["stage"] == "evidence_intelligence"
    )
    assert stage["status"] == "skipped"
