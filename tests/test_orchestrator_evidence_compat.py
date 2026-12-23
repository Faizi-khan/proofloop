from backend.agents.orchestrator import OrchestratorAgent


def test_orchestrator_accepts_evidence_id_and_status_fields():
    report = OrchestratorAgent().investigate(
        {"description": "I purchased a laptop online, but it arrived damaged. I want a refund."},
        case={},
        evidence=[
            {
                "evidence_id": "payment_record",
                "status": "accepted",
                "content": "Payment completed."
            },
            {
                "evidence_id": "order_record",
                "status": "accepted",
                "content": "Laptop order confirmed."
            },
            {
                "evidence_id": "refund_policy",
                "status": "accepted",
                "content": "Refunds are allowed for damaged items."
            },
            {
                "evidence_id": "delivery_status",
                "status": "accepted",
                "content": "Customer received a damaged laptop."
            },
        ],
        facts={
            "purchase_age_days": 3,
            "proof_of_purchase": True,
            "item_condition": "damaged",
        },
    )

    challenge = next(
        stage for stage in report["stages"]
        if stage["stage"] == "challenge"
    )

    assert challenge["status"] == "passed"
    assert challenge["details"]["passed"] is True
    assert report["status"] == ("escalated" if report["escalation_required"] else "ready_for_human_decision")


def test_orchestrator_preserves_legacy_evidence_fields():
    report = OrchestratorAgent().investigate(
        {"description": "I purchased a laptop online, but it arrived damaged. I want a refund."},
        case={},
        evidence=[
            {
                "evidence_type": "payment_record",
                "review_status": "accepted",
                    "content": "Payment was completed successfully."
            },
            {
                "evidence_type": "order_record",
                "review_status": "accepted",
                    "content": "The laptop order is confirmed."
            },
            {
                "evidence_type": "refund_policy",
                "review_status": "accepted",
                    "content": "The refund policy permits refunds for damaged items."
            },
            {
                "evidence_type": "delivery_status",
                "review_status": "accepted",
                    "content": "The laptop was delivered to the customer."
            },
        ],
        facts={
            "purchase_age_days": 3,
            "proof_of_purchase": True,
            "item_condition": "damaged",
        },
    )

    challenge = next(
        stage for stage in report["stages"]
        if stage["stage"] == "challenge"
    )

    assert challenge["status"] == "passed"
