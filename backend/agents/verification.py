class VerificationAgent:

    def verify(self, action):
        findings = []
        receipt = action.get("receipt") or {}

        required = [
            "receipt_id",
            "reference",
            "amount_minor",
            "currency",
            "provider"
        ]

        missing = [field for field in required if not receipt.get(field)]

        if missing:
            findings.append({
                "code": "INCOMPLETE_RECEIPT",
                "severity": "blocking",
                "details": missing
            })

        if receipt.get("amount_minor") != action.get("amount_minor"):
            findings.append({
                "code": "AMOUNT_MISMATCH",
                "severity": "blocking",
                "details": "Receipt amount does not match the action."
            })

        if receipt.get("currency") != action.get("currency"):
            findings.append({
                "code": "CURRENCY_MISMATCH",
                "severity": "blocking",
                "details": "Receipt currency does not match the action."
            })

        if action.get("execution_status") != "simulated_success":
            findings.append({
                "code": "EXECUTION_NOT_SUCCESSFUL",
                "severity": "blocking",
                "details": action.get("execution_status")
            })

        passed = len(findings) == 0

        return {
            "agent": "VerificationAgent",
            "verification_status": "verified" if passed else "failed",
            "passed": passed,
            "findings": findings,
            "verification_scope": (
                "Checks internal simulator receipt consistency. "
                "Does not verify a real payment or bank transaction."
            )
        }
