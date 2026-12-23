from datetime import datetime, timezone
from uuid import uuid4

from backend.agents.intake import IntakeAgent
from backend.agents.challenge import ChallengeAgent
from backend.agents.policy import PolicyAgent
from backend.agents.evidence_intelligence import EvidenceIntelligenceAgent
from backend.agents.multi_agent_reasoning import MultiAgentReasoningAgent
from backend.agents.adversarial_verifier import AdversarialVerifier


class OrchestratorAgent:
    """Coordinates a staged PROOFLOOP investigation."""

    def __init__(self):
        self.intake = IntakeAgent()
        self.challenge = ChallengeAgent()
        self.policy = PolicyAgent()
        self.evidence_intelligence = EvidenceIntelligenceAgent()
        self.multi_agent_reasoning = MultiAgentReasoningAgent()
        self.adversarial_verifier = AdversarialVerifier()

    def investigate(self, request, case=None, evidence=None, facts=None, on_stage=None):
        run_id = str(uuid4())
        started = datetime.now(timezone.utc).isoformat()
        stages = []
        evidence = evidence if isinstance(evidence, list) else []
        facts = facts if isinstance(facts, dict) else {}

        intelligence = {
            "mode": "not_run",
            "investigator_findings": [],
            "reviewer_reviews": [],
            "verifier_findings": [],
            "disagreements": [],
            "escalation_required": False
        }

        def stage(name, status, details):
            stage_record = {
                "stage": name,
                "status": status,
                "details": details
            }
            stages.append(stage_record)
            if callable(on_stage):
                try:
                    on_stage(stage_record)
                except Exception:
                    # Activity logging must not change agent decisions.
                    pass

        def finish(status, summary):
            return self._result(
                run_id,
                started,
                status,
                stages,
                summary,
                intelligence
            )

        try:
            intake_result = self.intake.investigate(request)
            stage("intake", "completed", intake_result)

            claims = request.get("claims")
            if not isinstance(claims, list):
                description = request.get("description", "")
                claims = [description] if description else []

            normalized_evidence = []
            for index, item in enumerate(evidence):
                if not isinstance(item, dict):
                    continue

                normalized = dict(item)
                normalized["id"] = str(
                    normalized.get("id")
                    or normalized.get("evidence_id")
                    or f"E{index + 1}"
                )
                normalized["source"] = str(
                    normalized.get("source")
                    or normalized.get("evidence_type")
                    or "unspecified"
                )
                normalized_evidence.append(normalized)

            has_usable_evidence = bool(normalized_evidence) and all(
                isinstance(item.get("content"), str)
                and bool(item["content"].strip())
                for item in normalized_evidence
            )

            if claims and evidence:
                intelligence_result = self.evidence_intelligence.analyze(
                    claims, evidence
                )
                stage(
                    "evidence_intelligence",
                    "analysed",
                    intelligence_result
                )
            else:
                stage(
                    "evidence_intelligence",
                    "skipped",
                    {"reason": "Claims or evidence were not supplied."}
                )

            # Two separate cloud-model calls: investigator and reviewer.
            if claims and has_usable_evidence:
                ai_result = self.multi_agent_reasoning.run(
                    claims, normalized_evidence
                )

                ai_findings = ai_result.get(
                    "investigator", {}
                ).get("findings", [])

                intelligence["mode"] = ai_result.get("mode", "unknown")
                intelligence["reviewer_reviews"] = ai_result.get(
                    "adversarial_reviewer", {}
                ).get("reviews", [])

                for finding in ai_findings:
                    item = dict(finding)
                    conclusion = item.get("conclusion", "uncertain")
                    item["status"] = {
                        "supported": "potentially_supported",
                        "unsupported": "unsupported",
                        "contradicted": "contradicted",
                        "uncertain": "uncertain"
                    }.get(conclusion, "uncertain")
                    intelligence["investigator_findings"].append(item)

                disagreements = ai_result.get("disagreements", [])
                intelligence["disagreements"].extend(disagreements)

                ai_escalation = bool(
                    ai_result.get("escalation_required", True)
                )
                intelligence["escalation_required"] |= ai_escalation

                stage(
                    "multi_agent_reasoning",
                    (
                        "completed"
                        if ai_result.get("mode") == "cloud_multi_agent"
                        and ai_result.get("status") == "review_required"
                        else "escalated"
                    ),
                    ai_result
                )
            else:
                intelligence["mode"] = "skipped"
                intelligence["escalation_required"] = True
                stage(
                    "multi_agent_reasoning",
                    "skipped",
                    {
                        "reason": (
                            "Usable claims and evidence content are required."
                        )
                    }
                )

            # A separate local heuristic check against the original evidence.
            if claims and has_usable_evidence:
                try:
                    verifier_result = self.adversarial_verifier.verify(
                        claims, normalized_evidence
                    )

                    intelligence["verifier_findings"] = (
                        verifier_result.get("findings", [])
                    )
                    intelligence["escalation_required"] |= bool(
                        verifier_result.get("escalation_required")
                    )

                    stage(
                        "adversarial_verification",
                        (
                            "escalated"
                            if verifier_result.get("escalation_required")
                            else "review_required"
                        ),
                        verifier_result
                    )
                except Exception as exc:
                    intelligence["escalation_required"] = True
                    stage(
                        "adversarial_verification",
                        "error",
                        {
                            "error": str(exc),
                            "reason": "Heuristic verification did not complete."
                        }
                    )
            else:
                intelligence["escalation_required"] = True
                stage(
                    "adversarial_verification",
                    "skipped",
                    {
                        "reason": (
                            "Usable claims and evidence content are required."
                        )
                    }
                )

            if case is None:
                return finish(
                    "awaiting_case",
                    "Intake completed. A stored case is required."
                )

            case_context = dict(case)

            defaults = {
                "incident_type": intake_result.get(
                    "incident_type", intake_result.get("category")
                ),
                "confidence": intake_result.get("confidence"),
                "needs_human_review": intake_result.get(
                    "needs_human_review"
                ),
                "required_evidence": intake_result.get(
                    "required_evidence"
                ),
            }

            for key, value in defaults.items():
                if key not in case_context and value is not None:
                    case_context[key] = value

            challenge_evidence = []
            for item in evidence:
                if not isinstance(item, dict):
                    continue

                normalized = dict(item)
                if not normalized.get("evidence_type"):
                    normalized["evidence_type"] = (
                        normalized.get("evidence_id")
                        or normalized.get("id")
                    )

                if not normalized.get("review_status"):
                    normalized["review_status"] = normalized.get("status")

                challenge_evidence.append(normalized)

            challenge_result = self.challenge.investigate(
                case_context, challenge_evidence
            )
            challenge_passed = challenge_result.get("passed") is True

            stage(
                "challenge",
                "passed" if challenge_passed else "blocked",
                challenge_result
            )

            if not challenge_passed:
                return finish(
                    "blocked",
                    "Challenge Agent found unresolved issues."
                )

            policy_result = self.policy.evaluate(case_context, facts)
            policy_passed = policy_result.get("passed") is True

            stage(
                "policy",
                "passed" if policy_passed else "blocked",
                policy_result
            )

            if not policy_passed:
                return finish(
                    "blocked",
                    "Policy requirements were not satisfied."
                )

            if intelligence["escalation_required"]:
                return finish(
                    "escalated",
                    "Automated checks passed, but unresolved AI or evidence "
                    "escalation blocks approval. Human review is required "
                    "before any decision or action."
                )

            summary = (
                "Automated checks passed. Human approval is required."
            )
            return finish("ready_for_human_decision", summary)

        except Exception as exc:
            stage("orchestration", "error", {"error": str(exc)})
            return finish(
                "error",
                "Investigation stopped because a stage failed."
            )

    @staticmethod
    def _result(
        run_id, started, status, stages, summary, intelligence=None
    ):
        intelligence = intelligence or {}

        return {
            "run_id": run_id,
            "started_at": started,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "status": status,
            "summary": summary,
            "stages": stages,
            "intelligence": intelligence,
            "escalation_required": bool(
                intelligence.get("escalation_required", False)
            ),
            "approval_blocked": status in (
                "escalated", "blocked", "error", "awaiting_case"
            ),
            "human_approval_required": True
        }
