import pytest

from backend.agents.adversarial_verifier import AdversarialVerifier


def test_supported_claim_is_review_required():
    result = AdversarialVerifier().verify(
        ["Payment received 500 rupees"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received 500 rupees"
        }]
    )

    assert result["status"] == "review_required"
    assert result["findings"][0]["status"] == "potentially_supported"


def test_unsupported_claim_is_blocked():
    result = AdversarialVerifier().verify(
        ["Customer received replacement laptop"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received 500 rupees"
        }]
    )

    assert result["status"] == "blocked"
    assert result["escalation_required"] is True


def test_conflicting_polarity_is_flagged():
    result = AdversarialVerifier().verify(
        ["Payment received"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment not received"
        }]
    )

    assert result["findings"][0]["status"] == "contradicted"


def test_disagreement_with_investigator_is_recorded():
    result = AdversarialVerifier().verify(
        ["Customer received replacement laptop"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received"
        }],
        investigator_findings=[{
            "claim": "Customer received replacement laptop",
            "status": "supported"
        }]
    )

    assert len(result["disagreements"]) == 1
    assert result["escalation_required"] is True


def test_source_quality_does_not_claim_authenticity():
    result = AdversarialVerifier().verify(
        ["Payment received 500 rupees"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received 500 rupees"
        }]
    )

    assert result["source_quality"]["score"] == 1.0
    assert "authenticity" in result["source_quality"]["basis"]


def test_empty_claims_rejected():
    with pytest.raises(ValueError):
        AdversarialVerifier().verify([], [])


def test_invalid_evidence_rejected():
    with pytest.raises(ValueError):
        AdversarialVerifier().verify(["Payment received"], ["bad"])


def test_missing_evidence_escalates():
    result = AdversarialVerifier().verify(
        ["Customer received replacement laptop"], []
    )

    assert result["status"] == "blocked"
    assert result["human_review_required"] is True


def test_invalid_investigator_findings_rejected():
    with pytest.raises(ValueError):
        AdversarialVerifier().verify(
            ["Payment received"], [], investigator_findings="invalid"
        )


def test_multiple_claims_are_reviewed():
    result = AdversarialVerifier().verify(
        ["Payment received 500 rupees", "Laptop delivered"],
        [{
            "id": "E1",
            "source": "payment_record",
            "content": "Payment received 500 rupees"
        }]
    )

    assert len(result["findings"]) == 2
    assert result["findings"][1]["status"] == "unsupported"
