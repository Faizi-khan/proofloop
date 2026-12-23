from datetime import datetime, timezone


class IntakeAgent:
    MAX_LENGTH = 5000

    RULES = {
        "refund": {
            "keywords": [
                "refund", "reimbursement", "reimburse",
                "money back", "return my money"
            ],
            "evidence": [
                "payment_record", "order_record",
                "refund_policy", "delivery_status"
            ]
        },
        "delivery": {
            "keywords": [
                "delivery", "shipment", "package",
                "tracking", "not arrived", "never arrived",
                "not received", "missing parcel"
            ],
            "evidence": [
                "order_record", "tracking_record",
                "delivery_confirmation"
            ]
        },
        "payment": {
            "keywords": [
                "payment", "charged", "transaction",
                "billing", "double charged", "charged twice",
                "duplicate charge"
            ],
            "evidence": [
                "payment_record", "transaction_history",
                "order_record"
            ]
        },
        "account": {
            "keywords": [
                "login", "password", "account", "locked account",
                "account access", "sign in"
            ],
            "evidence": [
                "account_record", "identity_verification",
                "access_logs"
            ]
        }
    }

    def investigate(self, request):
        if not isinstance(request, dict):
            raise ValueError("Request must be a JSON object")

        description = request.get("description")

        if not isinstance(description, str):
            raise ValueError("Description must be text")

        description = description.strip()

        if not description:
            raise ValueError("Description cannot be empty")

        if len(description) > self.MAX_LENGTH:
            raise ValueError("Description is too long")

        text = description.lower()

        scores = {
            category: sum(
                1 for keyword in rule["keywords"]
                if keyword in text
            )
            for category, rule in self.RULES.items()
        }

        # Explicit refund requests take priority.
        if any(word in text for word in [
            "refund", "reimbursement", "reimburse",
            "money back", "return my money"
        ]):
            incident_type = "refund"
        else:
            highest = max(scores.values())
            winners = [
                category for category, score in scores.items()
                if score == highest and score > 0
            ]

            incident_type = (
                winners[0] if len(winners) == 1 else "general"
            )

        ambiguous = (
            incident_type == "general"
            and max(scores.values()) > 0
        )

        if incident_type == "general":
            evidence = [
                "incident_record",
                "relevant_business_policy"
            ]
            confidence = 0.35 if not ambiguous else 0.40
        else:
            score = scores[incident_type]
            evidence = self.RULES[incident_type]["evidence"]
            confidence = min(0.95, 0.60 + score * 0.12)

        priority = (
            "high" if incident_type in ["refund", "payment"]
            else "normal"
        )

        return {
            "agent": "IntakeAgent",
            "incident_type": incident_type,
            "description": description,
            "confidence": round(confidence, 2),
            "priority": priority,
            "needs_human_review": (
                ambiguous or confidence < 0.65
            ),
            "required_evidence": evidence,
            "status": "awaiting_evidence",
            "created_at": datetime.now(
                timezone.utc
            ).isoformat()
        }
