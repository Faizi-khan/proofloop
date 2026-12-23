import json
import os
import re
import urllib.request
import urllib.error


class MultiAgentReasoningAgent:
    """
    Two-role AI reasoning system.

    Investigator and adversarial reviewer make separate model calls.
    Evidence references are validated locally.
    Without credentials, the system explicitly reports fallback mode.
    """

    def __init__(self):
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.model = os.getenv(
            "PROOFLOOP_LLM_MODEL", "gpt-4.1-mini"
        )
        self.endpoint = os.getenv(
            "PROOFLOOP_LLM_ENDPOINT",
            "https://api.openai.com/v1/chat/completions"
        )

    def _call_model(self, system_prompt, user_data):
        if not self.api_key:
            raise RuntimeError("AI API key is not configured")

        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(user_data, ensure_ascii=False)
                }
            ]
        }

        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            },
            method="POST"
        )

        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))

        content = result["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("Invalid model response")

        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("Model must return a JSON object")

        return parsed

    @staticmethod
    def _validate_input(claims, evidence):
        if not isinstance(claims, list) or not claims:
            raise ValueError("Claims must be a non-empty list")

        if len(claims) > 30:
            raise ValueError("Too many claims")

        for claim in claims:
            if not isinstance(claim, str) or not claim.strip():
                raise ValueError("Claims must be non-empty text")
            if len(claim) > 12000:
                raise ValueError("Claim is too long")

        if not isinstance(evidence, list):
            raise ValueError("Evidence must be a list")

        if len(evidence) > 50:
            raise ValueError("Too many evidence items")

        ids = set()
        clean = []

        for index, item in enumerate(evidence):
            if not isinstance(item, dict):
                raise ValueError("Evidence items must be objects")

            evidence_id = str(item.get("id", f"E{index + 1}"))
            content = item.get("content", "")

            if not evidence_id.strip():
                raise ValueError("Evidence ID cannot be empty")

            if evidence_id in ids:
                raise ValueError("Duplicate evidence ID")

            if not isinstance(content, str) or not content.strip():
                raise ValueError("Evidence content must be non-empty text")

            if len(content) > 12000:
                raise ValueError("Evidence content is too long")

            ids.add(evidence_id)
            clean.append({
                "id": evidence_id,
                "content": content,
                "source": str(item.get("source", "unspecified"))
            })

        return clean

    @staticmethod
    def _validate_findings(result, valid_ids):
        if not isinstance(result, dict):
            raise ValueError("Invalid investigator output")

        findings = result.get("findings")
        if not isinstance(findings, list):
            raise ValueError("Investigator findings are missing")

        validated = []

        for item in findings:
            if not isinstance(item, dict):
                raise ValueError("Invalid finding")

            claim = item.get("claim")
            refs = item.get("evidence_ids", [])

            if not isinstance(claim, str) or not claim.strip():
                raise ValueError("Finding has invalid claim")

            if not isinstance(refs, list):
                raise ValueError("Evidence references must be a list")

            if any(not isinstance(ref, str) for ref in refs):
                raise ValueError("Evidence IDs must be text")

            if not set(refs).issubset(valid_ids):
                raise ValueError("Model referenced unknown evidence")

            validated.append({
                "claim": claim,
                "conclusion": str(item.get("conclusion", "uncertain")),
                "reasoning": str(item.get("reasoning", ""))[:3000],
                "evidence_ids": list(dict.fromkeys(refs))
            })

        return validated

    @staticmethod
    def _validate_review(result, valid_ids):
        if not isinstance(result, dict):
            raise ValueError("Invalid adversarial output")

        reviews = result.get("reviews")
        if not isinstance(reviews, list):
            raise ValueError("Adversarial reviews are missing")

        validated = []

        for item in reviews:
            if not isinstance(item, dict):
                raise ValueError("Invalid adversarial review")

            refs = item.get("evidence_ids", [])
            if not isinstance(refs, list):
                raise ValueError("Review evidence references must be a list")

            if any(not isinstance(ref, str) for ref in refs):
                raise ValueError("Review evidence IDs must be text")

            if not set(refs).issubset(valid_ids):
                raise ValueError("Reviewer referenced unknown evidence")

            validated.append({
                "claim": str(item.get("claim", "")),
                "assessment": str(item.get("assessment", "uncertain")),
                "reasoning": str(item.get("reasoning", ""))[:3000],
                "evidence_ids": list(dict.fromkeys(refs)),
                "challenge": str(item.get("challenge", ""))[:2000]
            })

        return validated

    def run(self, claims, evidence):
        evidence = self._validate_input(claims, evidence)
        valid_ids = {item["id"] for item in evidence}

        investigator_prompt = """
You are the PROOFLOOP Investigator.

Analyze every supplied claim against the supplied evidence.
Do not invent facts or evidence.
For each claim return:
- claim
- conclusion: supported, unsupported, contradicted, or uncertain
- reasoning
- evidence_ids: only IDs actually supplied

Return JSON:
{"findings":[...]}
Be conservative. Evidence does not automatically prove authenticity.
"""

        reviewer_prompt = """
You are the PROOFLOOP independent Adversarial Reviewer.

You are reviewing another agent's conclusions.
Do not simply agree with the investigator.
Independently inspect the original claims and evidence.
Look for contradictions, unsupported leaps, missing evidence,
weak sources and alternative explanations.

For each claim return:
- claim
- assessment: agree, challenge, or uncertain
- reasoning
- evidence_ids: only supplied IDs
- challenge: the strongest objection or an explanation if none exists

Return JSON:
{"reviews":[...]}
Do not invent facts. Do not treat metadata as proof of authenticity.
"""

        try:
            investigator_raw = self._call_model(
                investigator_prompt,
                {"claims": claims, "evidence": evidence}
            )

            findings = self._validate_findings(
                investigator_raw, valid_ids
            )

            reviewer_raw = self._call_model(
                reviewer_prompt,
                {
                    "claims": claims,
                    "evidence": evidence,
                    "investigator_findings": findings
                }
            )

            reviews = self._validate_review(
                reviewer_raw, valid_ids
            )

            review_map = {
                item["claim"]: item for item in reviews
            }

            disagreements = []
            for finding in findings:
                review = review_map.get(finding["claim"])
                if review and review["assessment"] == "challenge":
                    disagreements.append(finding["claim"])

            complete = len(reviews) == len(findings)

            return {
                "version": "1.3.0",
                "mode": "cloud_multi_agent",
                "status": (
                    "review_required"
                    if complete else "incomplete_review"
                ),
                "investigator": {
                    "agent": "PROOFLOOP_INVESTIGATOR_AI",
                    "findings": findings
                },
                "adversarial_reviewer": {
                    "agent": "PROOFLOOP_ADVERSARIAL_AI",
                    "reviews": reviews
                },
                "disagreements": disagreements,
                "escalation_required": bool(disagreements) or not complete,
                "human_approval_required": True,
                "limitations": [
                    "AI conclusions can be wrong.",
                    "Evidence authenticity is not established by text analysis.",
                    "Both roles use the configured model provider.",
                    "A human must review the result before action."
                ]
            }

        except Exception as exc:
            # Never represent a failed model call as successful AI reasoning.
            return {
                "version": "1.3.0",
                "mode": "fallback",
                "status": "ai_unavailable",
                "reason": str(exc)[:300],
                "investigator": {"findings": []},
                "adversarial_reviewer": {"reviews": []},
                "disagreements": [],
                "escalation_required": True,
                "human_approval_required": True,
                "limitations": [
                    "Cloud AI reasoning did not complete.",
                    "No AI conclusion has been established.",
                    "Do not execute actions using this fallback result."
                ]
            }
