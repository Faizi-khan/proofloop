from backend.agents.orchestrator import OrchestratorAgent


def test_missing_evidence_blocks_instead_of_error():
    result = OrchestratorAgent().investigate(
        {"description": "I received a damaged laptop and want a refund."},
        case={},
        evidence=[],
        facts={},
    )

    assert result["status"] == "blocked"

    challenge = next(
        stage for stage in result["stages"]
        if stage["stage"] == "challenge"
    )

    assert challenge["status"] == "blocked"
    assert any(
        finding["code"] == "MISSING_EVIDENCE"
        for finding in challenge["details"]["findings"]
    )


def test_complete_evidence_can_reach_human_decision():
    request = {
        "description": "I received a damaged laptop and want a refund."
    }

    evidence = [
        {
            "evidence_type": evidence_type,
            "review_status": "accepted",
            "content": "Verified supporting evidence for the refund claim.",
        }
        for evidence_type in [
            "payment_record",
            "order_record",
            "refund_policy",
            "delivery_status",
        ]
    ]

    result = OrchestratorAgent().investigate(
        request,
        case={},
        evidence=evidence,
        facts={
            "purchase_age_days": 3,
            "proof_of_purchase": True,
            "item_condition": "damaged",
        },
    )

    assert result["status"] == ("escalated" if result["escalation_required"] else "ready_for_human_decision")
    assert result["human_approval_required"] is True
    assert any(
        stage["stage"] == "challenge" and stage["status"] == "passed"
        for stage in result["stages"]
    )
    assert any(
        stage["stage"] == "policy" and stage["status"] == "passed"
        for stage in result["stages"]
    )


def test_existing_case_values_are_preserved():
    agent = OrchestratorAgent()

    original_investigate = agent.challenge.investigate
    captured = {}

    def capture_case(case, evidence):
        captured.update(case)
        return original_investigate(case, evidence)

    agent.challenge.investigate = capture_case

    supplied_case = {
        "incident_type": "refund",
        "confidence": 0.80,
        "needs_human_review": False,
        "required_evidence": ["custom_record"],
    }

    agent.investigate(
        {"description": "I want a refund for my purchase."},
        case=supplied_case,
        evidence=[],
        facts={},
    )

    assert captured["required_evidence"] == ["custom_record"]
    assert captured["confidence"] == 0.80
