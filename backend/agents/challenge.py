class ChallengeAgent:

    def investigate(self, case, evidence):
        findings = []

        required = set(case["required_evidence"])

        accepted = {
            item["evidence_type"]
            for item in evidence
            if item["review_status"] == "accepted"
        }

        rejected = {
            item["evidence_type"]
            for item in evidence
            if item["review_status"] == "rejected"
        }

        missing = sorted(required - accepted)

        if missing:
            findings.append({
                "code": "MISSING_EVIDENCE",
                "severity": "blocking",
                "details": missing
            })

        if rejected:
            findings.append({
                "code": "REJECTED_EVIDENCE",
                "severity": "blocking",
                "details": sorted(rejected)
            })

        if case["confidence"] < 0.65:
            findings.append({
                "code": "LOW_CONFIDENCE",
                "severity": "blocking",
                "details": case["confidence"]
            })

        if case["needs_human_review"]:
            findings.append({
                "code": "HUMAN_REVIEW_REQUIRED",
                "severity": "blocking",
                "details": "Intake classification requires human review"
            })

        blocking = any(
            finding["severity"] == "blocking"
            for finding in findings
        )

        return {
            "agent": "ChallengeAgent",
            "challenge_status": "blocked" if blocking else "passed",
            "passed": not blocking,
            "findings": findings,
            "checks_performed": [
                "required_evidence",
                "rejected_evidence",
                "intake_confidence",
                "human_review_requirement"
            ],
            "warning": (
                "This is a rule-based challenge, not independent "
                "authentication of evidence contents."
            )
        }
