import json
from pathlib import Path


class PolicyAgent:

    def __init__(self):
        policy_path = (
            Path(__file__).parent.parent
            / "policies" / "refund.json"
        )
        with open(policy_path, encoding="utf-8") as file:
            self.refund_policy = json.load(file)

    def evaluate(self, case, facts):
        if not isinstance(facts, dict):
            raise ValueError("Facts must be a JSON object")

        if case["incident_type"] != "refund":
            return {
                "agent": "PolicyAgent",
                "policy_status": "blocked",
                "passed": False,
                "policy_id": None,
                "findings": [{
                    "code": "POLICY_NOT_CONFIGURED",
                    "severity": "blocking",
                    "details": (
                        "No policy is configured for this incident type."
                    )
                }]
            }

        required = [
            "purchase_age_days",
            "proof_of_purchase",
            "item_condition"
        ]

        missing = [
            field for field in required
            if field not in facts
        ]

        if missing:
            return {
                "agent": "PolicyAgent",
                "policy_status": "blocked",
                "passed": False,
                "policy_id": self.refund_policy["policy_id"],
                "findings": [{
                    "code": "MISSING_POLICY_FACTS",
                    "severity": "blocking",
                    "details": missing
                }]
            }

        age = facts["purchase_age_days"]
        proof = facts["proof_of_purchase"]
        condition = facts["item_condition"]

        if isinstance(age, bool) or not isinstance(age, int) or age < 0:
            raise ValueError(
                "purchase_age_days must be a non-negative integer"
            )

        if not isinstance(proof, bool):
            raise ValueError("proof_of_purchase must be true or false")

        if not isinstance(condition, str):
            raise ValueError("item_condition must be text")

        condition = condition.strip().lower()

        if not condition:
            raise ValueError("item_condition cannot be empty")

        findings = []

        if age > self.refund_policy["refund_window_days"]:
            findings.append({
                "code": "REFUND_WINDOW_EXCEEDED",
                "severity": "blocking",
                "details": {
                    "purchase_age_days": age,
                    "allowed_days": self.refund_policy["refund_window_days"]
                }
            })

        if (
            self.refund_policy["require_proof_of_purchase"]
            and not proof
        ):
            findings.append({
                "code": "PROOF_OF_PURCHASE_MISSING",
                "severity": "blocking",
                "details": "Proof of purchase is required."
            })

        if condition not in self.refund_policy["eligible_conditions"]:
            findings.append({
                "code": "INELIGIBLE_ITEM_CONDITION",
                "severity": "blocking",
                "details": condition
            })

        passed = len(findings) == 0

        return {
            "agent": "PolicyAgent",
            "policy_status": "passed" if passed else "blocked",
            "passed": passed,
            "policy_id": self.refund_policy["policy_id"],
            "policy_version": self.refund_policy["version"],
            "findings": findings,
            "facts_evaluated": {
                "purchase_age_days": age,
                "proof_of_purchase": proof,
                "item_condition": condition
            },
            "disclaimer": (
                "Evaluation uses supplied facts and a demonstration policy. "
                "It does not independently verify facts or establish "
                "a real business's legal obligations."
            )
        }
