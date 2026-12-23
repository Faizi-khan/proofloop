class TraceabilityAgent:
    def build(self, report):
        if not isinstance(report, dict):
            raise ValueError("Investigation report must be an object")

        claims = {}
        history = []
        escalation = bool(report.get("escalation_required", False))

        def add(finding, role):
            nonlocal escalation

            if not isinstance(finding, dict):
                return

            claim = (
                finding.get("claim")
                or finding.get("claim_text")
                or finding.get("text")
            )
            if not isinstance(claim, str) or not claim.strip():
                return

            claim = claim.strip()
            key = claim.casefold()

            item = claims.setdefault(key, {
                "claim": claim,
                "investigator": None,
                "verifier": None,
                "reviewer": None,
                "analysis": None,
                "evidence_ids": [],
                "explanation": []
            })

            item[role] = {
                "status": (
                    finding.get("status")
                    or finding.get("conclusion")
                    or finding.get("assessment")
                    or "unspecified"
                ),
                "reasoning": (
                    finding.get("reasoning")
                    or finding.get("explanation")
                    or finding.get("challenge")
                    or ""
                )
            }

            ids = (
                finding.get("evidence_ids")
                or finding.get("supporting_evidence_ids")
                or finding.get("matched_evidence_ids")
                or finding.get("matching_evidence_ids")
                or finding.get("contradicting_evidence_ids")
                or []
            )

            if isinstance(ids, list):
                for evidence_id in ids:
                    if isinstance(evidence_id, str) and evidence_id:
                        if evidence_id not in item["evidence_ids"]:
                            item["evidence_ids"].append(evidence_id)

        intelligence = report.get("intelligence", {})
        if not isinstance(intelligence, dict):
            intelligence = {}

        for finding in intelligence.get("investigator_findings", []):
            add(finding, "investigator")

        for finding in intelligence.get("verifier_findings", []):
            add(finding, "verifier")

        for finding in intelligence.get("reviewer_reviews", []):
            if isinstance(finding, dict):
                claim = finding.get("claim")
                key = claim.casefold() if isinstance(claim, str) else None
                if key and key in claims:
                    claims[key]["reviewer"] = {
                        "status": finding.get("assessment", "unspecified"),
                        "reasoning": finding.get("reasoning", ""),
                        "challenge": finding.get("challenge", "")
                    }

        escalation |= bool(intelligence.get("escalation_required", False))

        stages = report.get("stages", [])
        if isinstance(stages, list):
            for stage in stages:
                if not isinstance(stage, dict):
                    continue

                name = stage.get("stage", "unknown")
                details = stage.get("details", {})

                history.append({
                    "stage": name,
                    "status": stage.get("status", "unspecified")
                })

                if name == "evidence_intelligence" and isinstance(details, dict):
                    for field in ("findings", "claims", "results", "analyses"):
                        values = details.get(field, [])
                        if isinstance(values, list):
                            for finding in values:
                                add(finding, "analysis")

                if name in ("challenge", "policy"):
                    if isinstance(details, dict) and details.get("passed") is False:
                        escalation = True

        for item in claims.values():
            if (
                item["investigator"] is None
                and item["analysis"] is None
            ):
                item["explanation"].append(
                    "No investigator or evidence-analysis finding recorded."
                )

            if item["verifier"] is None:
                item["explanation"].append(
                    "No independent verifier finding recorded."
                )

            if not item["evidence_ids"]:
                item["explanation"].append(
                    "No linked evidence IDs were recorded."
                )

            investigator = item["investigator"]
            verifier = item["verifier"]

            if investigator and verifier:
                if (
                    str(investigator["status"]).casefold()
                    != str(verifier["status"]).casefold()
                ):
                    item["explanation"].append(
                        "Investigator and heuristic verifier assessments differ."
                    )
                    escalation = True

            reviewer = item["reviewer"]
            if reviewer and reviewer["status"] == "challenge":
                item["explanation"].append(
                    "The AI adversarial reviewer challenged this claim."
                )
                escalation = True

        decision = report.get("decision")
        if not isinstance(decision, dict):
            decision = {}

        return {
            "version": "2.0.0",
            "investigation_status": report.get("status", "unknown"),
            "ai_mode": intelligence.get("mode", "not_run"),
            "claims": list(claims.values()),
            "disagreements": intelligence.get("disagreements", []),
            "decision": {
                "value": decision.get("decision", decision.get("status")),
                "actor": decision.get("actor"),
                "reason": decision.get("reason")
            },
            "stage_history": history,
            "escalation_required": escalation,
            "human_review_required": True,
            "limitations": [
                "AI conclusions can be wrong and require human review.",
                "The heuristic verifier uses text matching, not factual authentication.",
                "Evidence IDs are references, not proof of authenticity.",
                "Both AI roles use the configured model provider.",
                "The heuristic verifier is not an independent AI model.",
                "Human approval remains required before action."
            ]
        }
