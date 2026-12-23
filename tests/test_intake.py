import pytest
from backend.agents.intake import IntakeAgent

agent = IntakeAgent()


@pytest.mark.parametrize("description,expected", [
    ("I want a refund for my order.", "refund"),
    ("Please reimburse my purchase.", "refund"),
    ("My shipment has not arrived.", "delivery"),
    ("My package is missing.", "delivery"),
    ("I was charged twice.", "payment"),
    ("There is a duplicate charge.", "payment"),
    ("I cannot login to my account.", "account"),
    ("I need help with my account.", "account"),
])
def test_classification(description, expected):
    result = agent.investigate({"description": description})
    assert result["incident_type"] == expected


def test_refund_priority():
    result = agent.investigate({
        "description": "My package is missing and I want a refund."
    })
    assert result["incident_type"] == "refund"


def test_general_classification():
    result = agent.investigate({
        "description": "I need some help."
    })
    assert result["incident_type"] == "general"


def test_confidence_range():
    result = agent.investigate({
        "description": "I want a refund."
    })
    assert 0 <= result["confidence"] <= 1


def test_evidence_present():
    result = agent.investigate({
        "description": "My shipment is missing."
    })
    assert result["required_evidence"]


def test_empty_rejected():
    with pytest.raises(ValueError):
        agent.investigate({"description": "  "})


def test_missing_rejected():
    with pytest.raises(ValueError):
        agent.investigate({})


def test_invalid_type_rejected():
    with pytest.raises(ValueError):
        agent.investigate("invalid")


def test_long_rejected():
    with pytest.raises(ValueError):
        agent.investigate({"description": "a" * 5001})
