import re


class AdversarialVerifier:
    """
    Independent evidence auditor.

    Reviews raw claims and evidence without trusting investigator findings.
    Uses conservative heuristics; it does not authenticate documents.
    """

    NEGATIONS = {
        "not", "never", "no", "without", "failed", "missing",
        "denied", "unpaid", "undelivered", "cancelled"
    }

    GENERIC = {
        "the", "and", "for", "with", "that", "this", "was",
        "were", "are", "from", "has", "have", "had", "not",
        "but", "into", "about", "our", "their", "your",
        "customer", "claim", "evidence"
    }

    def _tokens(self, value):
        return {
            word for word in re.findall(r"[a-z0-9]+", value.lower())
            if len(word) > 2 and word not in self.GENERIC
        }

    def _polarity(self, value):
        tokens = set(re.findall(r"[a-z0-9]+", value.lower()))
        return bool(tokens & self.NEGATIONS)

    def verify(self, claims, evidence, investigator_findings=None):
        if not isinstance(claims, list) or not claims:
            raise ValueError("Claims must be a non-empty list")

        if not isinstance(evidence, list):
            raise ValueError("Evidence must be a list")

        if len(claims) > 30 or len(evidence) > 50:
            raise ValueError("Input exceeds verification limits")

        for claim in claims:
            if not isinstance(claim, str) or not claim.strip():
                raise ValueError("Every claim must be non-empty text")
            if len(claim) > 12000:
                raise ValueError("Claim is too long")

        clean_evidence = []
        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                raise ValueError("Evidence items must be objects")

            content = item.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Evidence content must be non-empty text")

            if len(content) > 12000:
                raise ValueError("Evidence is too long")

            clean_evidence.append({
                "id": str(item.get("id", f"E{index + 1}")),
                "content": content,
                "source": str(item.get("source", "unspecified"))
            })

        findings = []
        disagreements = []

        for claim in claims:
            claim_tokens = self._tokens(claim)
            claim_polarity = self._polarity(claim)

            matching = []
            contradictions = []

            for item in clean_evidence:
                evidence_tokens = self._tokens(item["content"])
                overlap = claim_tokens & evidence_tokens

                if len(overlap) < 2:
                    continue

                if self._polarity(item["content"]) != claim_polarity:
                    contradictions.append(item["id"])
                else:
                    matching.append(item["id"])

            if contradictions:
                status = "contradicted"
            elif matching:
                status = "potentially_supported"
            else:
                status = "unsupported"

            findings.append({
                "claim": claim,
                "status": status,
                "supporting_evidence_ids": matching,
                "contradicting_evidence_ids": contradictions,
                "confidence": self._confidence(
                    status, matching, contradictions
                )
            })

        if investigator_findings is not None:
            if not isinstance(investigator_findings, list):
                raise ValueError("Investigator findings must be a list")

            investigator_map = {
                item.get("claim"): item
                for item in investigator_findings
                if isinstance(item, dict)
            }

            for finding in findings:
                original = investigator_map.get(finding["claim"])
                if original is None:
                    continue

                original_status = original.get("status")
                if original_status != finding["status"]:
                    disagreements.append({
                        "claim": finding["claim"],
                        "investigator_status": original_status,
                        "verifier_status": finding["status"]
                    })

        reliability = self._source_quality(clean_evidence)

        blocked = any(
            finding["status"] in {"unsupported", "contradicted"}
            for finding in findings
        )

        return {
            "verifier": "PROOFLOOP_ADVERSARIAL_VERIFIER",
            "status": "blocked" if blocked else "review_required",
            "findings": findings,
            "disagreements": disagreements,
            "source_quality": reliability,
            "escalation_required": bool(disagreements) or blocked,
            "human_review_required": True,
            "limitations": [
                "Text matching cannot establish factual truth.",
                "Source quality measures metadata completeness, not authenticity.",
                "Negation detection is heuristic and may miss complex language.",
                "This verifier is independent of investigator conclusions, "
                "but is not an independent AI model."
            ]
        }

    @staticmethod
    def _confidence(status, matching, contradictions):
        if status == "contradicted":
            return 0.35
        if status == "unsupported":
            return 0.20
        if matching:
            return 0.55
        return 0.20

    @staticmethod
    def _source_quality(evidence):
        if not evidence:
            return {
                "score": 0.0,
                "label": "no_evidence",
                "basis": "No evidence supplied."
            }

        complete = sum(
            bool(item["id"]) and
            item["source"] != "unspecified" and
            bool(item["content"].strip())
            for item in evidence
        )

        score = round(complete / len(evidence), 2)

        return {
            "score": score,
            "label": (
                "metadata_complete" if score == 1
                else "metadata_incomplete"
            ),
            "basis": (
                "Measures presence of evidence IDs, source labels and content. "
                "It does not establish source authenticity."
            )
        }
