from backend.security_v14 import configure_security
from backend.agents.multi_agent_reasoning import MultiAgentReasoningAgent
from backend.persistence_v11 import InvestigationStore
from backend.agents.orchestrator import OrchestratorAgent
from backend.agents.traceability import TraceabilityAgent
import os
from threading import Thread
import uuid
from datetime import datetime, timezone

from flask import Flask, request, jsonify

from backend.agents.intake import IntakeAgent
from backend.agents.challenge import ChallengeAgent
from backend.agents.policy import PolicyAgent
from backend.agents.execution import ExecutionAgent
from backend.agents.verification import VerificationAgent
from backend.storage import (
    initialize_database, insert_case, get_case, list_cases,
    get_statistics, add_evidence, list_evidence, review_evidence,
    make_decision, get_events, record_challenge, record_policy_result
)


def now():
    return datetime.now(timezone.utc).isoformat()


from backend.storage import (
    initialize_action_table,
    create_action,
    get_action,
    get_action_by_key,
    save_verification
)


def create_app(test_config=None):
    app = Flask(
        __name__,
        template_folder=os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "templates"
        )
    )
    app.config.update(
        DATABASE=os.environ.get(
            "PROOFLOOP_DB",
            os.path.join(
                os.path.dirname(os.path.dirname(__file__)),
                "data", "proofloop.db"
            )
        )
    )

    if test_config:
        app.config.update(test_config)

    initialize_database(app.config["DATABASE"])
    initialize_action_table(app.config["DATABASE"])
    agent = IntakeAgent()
    challenger = ChallengeAgent()
    policy_agent = PolicyAgent()
    execution_agent = ExecutionAgent()
    verification_agent = VerificationAgent()

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({
            "project": "PROOFLOOP",
            "status": "online",
            "version": "0.7.0",
            "release_version": "2.1.0"
        })

    @app.route("/api/v1/investigate", methods=["POST"])
    def investigate():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Request must be a JSON object"}), 400

        try:
            result = agent.investigate(data)
            result["case_id"] = str(uuid.uuid4())
            insert_case(app.config["DATABASE"], result)
            return jsonify(result), 201
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        except Exception:
            app.logger.exception("Case creation failed")
            return jsonify({"error": "Internal server error"}), 500

    @app.route("/api/v1/cases", methods=["GET"])
    def cases():
        try:
            limit = int(request.args.get("limit", 50))
            if not 1 <= limit <= 100:
                raise ValueError
        except ValueError:
            return jsonify({"error": "limit must be between 1 and 100"}), 400

        return jsonify({"cases": list_cases(app.config["DATABASE"], limit)})

    @app.route("/api/v1/cases/<case_id>", methods=["GET"])
    def case_detail(case_id):
        result = get_case(app.config["DATABASE"], case_id)
        if result is None:
            return jsonify({"error": "Case not found"}), 404
        return jsonify(result)

    @app.route("/api/v1/cases/<case_id>/evidence", methods=["GET"])
    def evidence_list(case_id):
        if get_case(app.config["DATABASE"], case_id) is None:
            return jsonify({"error": "Case not found"}), 404
        return jsonify({"evidence": list_evidence(
            app.config["DATABASE"], case_id
        )})

    @app.route("/api/v1/cases/<case_id>/evidence", methods=["POST"])
    def evidence_submit(case_id):
        case = get_case(app.config["DATABASE"], case_id)
        if case is None:
            return jsonify({"error": "Case not found"}), 404

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        evidence_type = data.get("evidence_type")
        reference = data.get("reference")
        source = data.get("source")
        notes = data.get("notes", "")

        if evidence_type not in case["required_evidence"]:
            return jsonify({
                "error": "Evidence type is not required for this case"
            }), 400

        if not all(isinstance(x, str) and x.strip()
                   for x in (reference, source)):
            return jsonify({
                "error": "reference and source must be non-empty text"
            }), 400

        if not isinstance(notes, str):
            return jsonify({"error": "notes must be text"}), 400

        if case["status"] in ("approved", "rejected", "closed"):
            return jsonify({"error": "Case is already decided or closed"}), 409

        evidence = {
            "evidence_type": evidence_type,
            "reference": reference.strip(),
            "source": source.strip(),
            "notes": notes.strip()
        }

        evidence_id = add_evidence(
            app.config["DATABASE"], case_id, evidence, now()
        )
        return jsonify({
            "evidence_id": evidence_id,
            "review_status": "submitted",
            "message": "Evidence metadata recorded; contents not independently verified."
        }), 201

    @app.route(
        "/api/v1/cases/<case_id>/evidence/<evidence_id>/review",
        methods=["POST"]
    )
    def evidence_review(case_id, evidence_id):
        if get_case(app.config["DATABASE"], case_id) is None:
            return jsonify({"error": "Case not found"}), 404

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        status = data.get("status")
        reviewer = data.get("reviewer")
        reason = data.get("reason")

        if status not in ("accepted", "rejected"):
            return jsonify({"error": "status must be accepted or rejected"}), 400

        if not all(isinstance(x, str) and x.strip()
                   for x in (reviewer, reason)):
            return jsonify({
                "error": "reviewer and reason are required"
            }), 400

        try:
            result = review_evidence(
                app.config["DATABASE"], case_id, evidence_id,
                status, reviewer.strip(), reason.strip(), now()
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 409

        if result is None:
            return jsonify({"error": "Evidence not found"}), 404

        return jsonify({
            "evidence": result,
            "case_status": get_case(
                app.config["DATABASE"], case_id
            )["status"]
        })

    @app.route("/api/v1/cases/<case_id>/decision", methods=["POST"])
    def decision(case_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        choice = data.get("decision")
        actor = data.get("actor")
        reason = data.get("reason")

        if choice not in ("approve", "reject"):
            return jsonify({"error": "decision must be approve or reject"}), 400

        if not all(isinstance(x, str) and x.strip()
                   for x in (actor, reason)):
            return jsonify({"error": "actor and reason are required"}), 400

        try:
            result = make_decision(
                app.config["DATABASE"], case_id,
                choice, actor.strip(), reason.strip(), now()
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 409

        if result is None:
            return jsonify({"error": "Case not found"}), 404

        return jsonify({
            "case_id": case_id,
            "status": result,
            "decision": choice,
            "actor": actor.strip(),
            "reason": reason.strip()
        })

    @app.route("/api/v1/cases/<case_id>/events", methods=["GET"])
    def case_events(case_id):
        if get_case(app.config["DATABASE"], case_id) is None:
            return jsonify({"error": "Case not found"}), 404
        return jsonify({"events": get_events(
            app.config["DATABASE"], case_id
        )})

    @app.route(
        "/api/v1/cases/<case_id>/challenge",
        methods=["POST"]
    )
    def challenge_case(case_id):
        case = get_case(app.config["DATABASE"], case_id)

        if case is None:
            return jsonify({"error": "Case not found"}), 404

        evidence = list_evidence(app.config["DATABASE"], case_id)

        result = challenger.investigate(case, evidence)

        record_challenge(
            app.config["DATABASE"],
            case_id,
            result,
            now()
        )

        return jsonify({
            "case_id": case_id,
            **result
        })

    @app.route(
        "/api/v1/cases/<case_id>/policy-check",
        methods=["POST"]
    )
    def policy_check(case_id):
        case = get_case(app.config["DATABASE"], case_id)

        if case is None:
            return jsonify({"error": "Case not found"}), 404

        if case["status"] != "ready_for_review":
            return jsonify({
                "error": "Evidence must be complete before policy evaluation"
            }), 409

        latest_challenge = next(
            (
                event for event in reversed(
                    get_events(app.config["DATABASE"], case_id)
                )
                if event["event_type"] == "challenge_completed"
            ),
            None
        )

        if (
            latest_challenge is None
            or latest_challenge["details"].get("challenge_status") != "passed"
        ):
            return jsonify({
                "error": "Challenge Agent must pass before policy evaluation"
            }), 409

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        try:
            result = policy_agent.evaluate(case, data.get("facts"))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        record_policy_result(
            app.config["DATABASE"], case_id, result, now()
        )

        return jsonify({
            "case_id": case_id,
            **result
        })

    @app.route(
        "/api/v1/cases/<case_id>/execute",
        methods=["POST"]
    )
    def execute_case(case_id):
        case = get_case(app.config["DATABASE"], case_id)

        if case is None:
            return jsonify({"error": "Case not found"}), 404

        if case["status"] != "approved":
            return jsonify({
                "error": "Execution blocked: case must be approved first"
            }), 409

        # Independently verify the recorded human approval.
        decision_events = [
            event for event in get_events(
                app.config["DATABASE"], case_id
            )
            if event.get("event_type") == "decision_recorded"
        ]

        latest_decision = (
            decision_events[-1] if decision_events else None
        )

        if latest_decision is None:
            return jsonify({
                "error": "Execution blocked: recorded approval not found"
            }), 409

        decision_details = latest_decision.get("details")

        if (
            not isinstance(decision_details, dict)
            or decision_details.get("decision") != "approve"
            or not isinstance(latest_decision.get("actor"), str)
            or not latest_decision["actor"].strip()
            or not isinstance(decision_details.get("reason"), str)
            or not decision_details["reason"].strip()
        ):
            return jsonify({
                "error": "Execution blocked: valid human approval required"
            }), 409

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        amount = data.get("amount_minor")
        currency = data.get("currency")
        key = data.get("idempotency_key")

        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            return jsonify({
                "error": "amount_minor must be a positive integer"
            }), 400

        if (
            not isinstance(currency, str)
            or len(currency) != 3
            or not currency.isalpha()
            or currency != currency.upper()
        ):
            return jsonify({
                "error": "currency must be a three-letter uppercase code"
            }), 400

        if not isinstance(key, str) or not key.strip():
            return jsonify({
                "error": "idempotency_key is required"
            }), 400

        key = key.strip()

        existing = get_action_by_key(app.config["DATABASE"], key)
        if existing is not None:
            if (
                existing["case_id"] == case_id
                and existing["amount_minor"] == amount
                and existing["currency"] == currency
            ):
                return jsonify({
                    "action": existing,
                    "idempotent_replay": True
                }), 200

            return jsonify({
                "error": "Idempotency key already belongs to another request"
            }), 409

        action = execution_agent.execute_refund(
            case_id, amount, currency, key
        )

        try:
            create_action(app.config["DATABASE"], action)
        except Exception:
            app.logger.exception("Action creation failed")
            return jsonify({
                "error": "Action could not be created; check for an existing action"
            }), 409

        return jsonify({
            "action": action,
            "idempotent_replay": False
        }), 201

    @app.route(
        "/api/v1/actions/<action_id>/verify",
        methods=["POST"]
    )
    def verify_action(action_id):
        action = get_action(app.config["DATABASE"], action_id)

        if action is None:
            return jsonify({"error": "Action not found"}), 404

        if action["verification_status"] == "verified":
            return jsonify({
                "action": action,
                "message": "Action was already verified"
            }), 200

        result = verification_agent.verify(action)

        save_verification(
            app.config["DATABASE"], action_id, result, now()
        )

        updated = get_action(app.config["DATABASE"], action_id)

        return jsonify({
            "action": updated,
            "verification": result
        }), 200

    @app.route("/api/v1/stats", methods=["GET"])
    def stats():
        return jsonify(get_statistics(app.config["DATABASE"]))

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "Route not found"}), 404


    @app.route("/api/v1/investigations/run", methods=["POST"])
    def run_orchestrated_investigation():
        payload = app.request_class.get_json if False else None
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({
                "error": "Request body must be a JSON object"
            }), 400

        investigation_request = data.get("request")
        if not isinstance(investigation_request, dict):
            return jsonify({
                "error": "A request object is required"
            }), 400

        case = data.get("case")
        evidence = data.get("evidence", [])
        facts = data.get("facts", {})

        if case is not None and not isinstance(case, dict):
            return jsonify({"error": "case must be an object"}), 400
        if not isinstance(evidence, list):
            return jsonify({"error": "evidence must be a list"}), 400
        if not isinstance(facts, dict):
            return jsonify({"error": "facts must be an object"}), 400

        orchestrator = OrchestratorAgent()
        report = orchestrator.investigate(
            investigation_request,
            case=case,
            evidence=evidence,
            facts=facts
        )

        return jsonify({
            "api_version": "1.0.0",
            "report_type": "orchestrated_investigation",
            "report": report
        }), 200


    @app.route("/api/v1/persistent-investigations", methods=["POST"])
    def create_persistent_investigation():
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        investigation_request = data.get("request")
        if not isinstance(investigation_request, dict):
            return jsonify({"error": "request object required"}), 400

        case = data.get("case")
        evidence = data.get("evidence", [])
        facts = data.get("facts", {})

        if case is not None and not isinstance(case, dict):
            return jsonify({"error": "case must be an object"}), 400
        if not isinstance(evidence, list):
            return jsonify({"error": "evidence must be a list"}), 400
        if not isinstance(facts, dict):
            return jsonify({"error": "facts must be an object"}), 400

        report = OrchestratorAgent().investigate(
            investigation_request,
            case=case,
            evidence=evidence,
            facts=facts
        )

        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )
        saved = store.create_run(data, report)

        return jsonify({
            "run": saved,
            "integrity": store.verify_chain(saved["run_id"])
        }), 201

    @app.route("/api/v1/persistent-investigations", methods=["GET"])
    def list_persistent_investigations():
        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )
        return jsonify({"investigations": store.list_runs()}), 200

    @app.route("/api/v1/persistent-investigations/<run_id>", methods=["GET"])
    def get_persistent_investigation(run_id):
        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )
        result = store.get_run(run_id)

        if result is None:
            return jsonify({"error": "Investigation not found"}), 404

        return jsonify(result), 200

    @app.route(
        "/api/v1/persistent-investigations/<run_id>/verify",
        methods=["GET"]
    )
    def verify_persistent_investigation(run_id):
        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )

        if store.get_run(run_id) is None:
            return jsonify({"error": "Investigation not found"}), 404

        result = store.verify_chain(run_id)
        return jsonify(result), 200

    @app.route(
        "/api/v1/persistent-investigations/<run_id>/retry",
        methods=["POST"]
    )
    def record_investigation_retry(run_id):
        data = request.get_json(silent=True) or {}
        reason = data.get("reason", "Manual retry requested")

        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )
        result = store.record_retry(run_id, reason)

        if result is None:
            return jsonify({"error": "Investigation not found"}), 404

        return jsonify({
            "run_id": run_id,
            "retry_count": result["retry_count"],
            "integrity": store.verify_chain(run_id)
        }), 200


    @app.route(
        "/api/v1/persistent-investigations/<run_id>/traceability",
        methods=["GET"]
    )
    def investigation_traceability(run_id):
        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )

        run = store.get_run(run_id)
        if run is None:
            return jsonify({"error": "Investigation not found"}), 404

        report = run.get("report", {})
        if not isinstance(report, dict):
            report = {}

        return jsonify({
            "run_id": run_id,
            "traceability": TraceabilityAgent().build(report),
            "chain_integrity": store.verify_chain(run_id),
            "human_approval_required": True
        }), 200


    @app.route("/api/v1/live-investigations/demo", methods=["POST"])
    def start_live_demo():
        """Start a fixed simulated scenario for public viewing."""
        demo_request = {
            "description": (
                "DEMO SCENARIO: A customer reports that a recently "
                "purchased laptop arrived damaged and requests a refund."
            ),
            "claims": [
                "The laptop arrived damaged and the customer requests "
                "a refund within the refund window."
            ]
        }

        demo_case = {
            "incident_type": "refund",
            "confidence": 0.72,
            "needs_human_review": False,
            "required_evidence": [
                "payment_record",
                "order_record",
                "refund_policy",
                "delivery_status"
            ]
        }

        demo_evidence = [
            {
                "id": "DEMO-PAYMENT-001",
                "evidence_type": "payment_record",
                "review_status": "accepted",
                "source": "SIMULATED DEMO DATA",
                "content": (
                    "SIMULATED DEMO PAYMENT RECORD. "
                    "A laptop purchase was completed seven days ago. "
                    "This is fictional sample text, not a real receipt."
                )
            },
            {
                "id": "DEMO-ORDER-001",
                "evidence_type": "order_record",
                "review_status": "accepted",
                "source": "SIMULATED DEMO DATA",
                "content": (
                    "SIMULATED DEMO ORDER RECORD. "
                    "The customer ordered one laptop. "
                    "This is fictional sample text, not a real order."
                )
            },
            {
                "id": "DEMO-POLICY-001",
                "evidence_type": "refund_policy",
                "review_status": "accepted",
                "source": "SIMULATED DEMO DATA",
                "content": (
                    "SIMULATED DEMO REFUND POLICY. "
                    "Refund requests are considered within 30 days. "
                    "Damaged items are an eligible condition. "
                    "This is sample text, not an authenticated seller policy."
                )
            },
            {
                "id": "DEMO-DELIVERY-001",
                "evidence_type": "delivery_status",
                "review_status": "accepted",
                "source": "SIMULATED DEMO DATA",
                "content": (
                    "SIMULATED DEMO DELIVERY RECORD. "
                    "The laptop package was reported as arriving damaged. "
                    "This is fictional sample text, not a carrier record."
                )
            }
        ]

        demo_facts = {
            "purchase_age_days": 7,
            "proof_of_purchase": True,
            "item_condition": "damaged"
        }

        payload = {
            "demo": True,
            "scenario": "damaged_laptop_refund",
            "request": demo_request,
            "case": demo_case,
            "evidence": demo_evidence,
            "facts": demo_facts
        }

        store_path = app.config.get(
            "INVESTIGATION_DATABASE",
            "data/proofloop_investigations.sqlite3"
        )
        store = InvestigationStore(store_path)
        saved = store.start_run(payload)
        run_id = saved["run_id"]

        def run_worker():
            worker_store = InvestigationStore(store_path)
            try:
                report = OrchestratorAgent().investigate(
                    demo_request,
                    case=demo_case,
                    evidence=demo_evidence,
                    facts=demo_facts,
                    on_stage=lambda item: worker_store.record_stage(
                        run_id, item
                    )
                )
                worker_store.complete_run(run_id, report)
            except Exception as exc:
                app.logger.exception(
                    "Live demo worker failed: %s", run_id
                )
                worker_store.fail_run(run_id, exc)

        Thread(
            target=run_worker,
            name=f"proofloop-demo-{run_id[:8]}",
            daemon=True
        ).start()

        return jsonify({
            "run_id": run_id,
            "status": "running",
            "demo": True,
            "notice": (
                "This is a simulated scenario using fictional evidence. "
                "No real case, approval, or payment action is performed."
            )
        }), 202

    @app.route("/api/v1/live-investigations", methods=["POST"])
    def start_live_investigation():
        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({"error": "JSON object required"}), 400

        investigation_request = data.get("request")
        if not isinstance(investigation_request, dict):
            return jsonify({"error": "request object required"}), 400

        case = data.get("case")
        evidence = data.get("evidence", [])
        facts = data.get("facts", {})

        if case is not None and not isinstance(case, dict):
            return jsonify({"error": "case must be an object"}), 400
        if not isinstance(evidence, list):
            return jsonify({"error": "evidence must be a list"}), 400
        if not isinstance(facts, dict):
            return jsonify({"error": "facts must be an object"}), 400

        store_path = app.config.get(
            "INVESTIGATION_DATABASE",
            "data/proofloop_investigations.sqlite3"
        )
        store = InvestigationStore(store_path)
        saved = store.start_run(data)
        run_id = saved["run_id"]

        def run_worker():
            worker_store = InvestigationStore(store_path)
            try:
                report = OrchestratorAgent().investigate(
                    investigation_request,
                    case=case,
                    evidence=evidence,
                    facts=facts,
                    on_stage=lambda item: worker_store.record_stage(
                        run_id, item
                    )
                )
                worker_store.complete_run(run_id, report)
            except Exception as exc:
                app.logger.exception(
                    "Live investigation worker failed: %s", run_id
                )
                worker_store.fail_run(run_id, exc)

        Thread(
            target=run_worker,
            name=f"proofloop-{run_id[:8]}",
            daemon=True
        ).start()

        return jsonify({
            "run_id": run_id,
            "status": "running",
            "activity_url": f"/api/v1/live-investigations/{run_id}"
        }), 202

    @app.route(
        "/api/v1/live-investigations/<run_id>",
        methods=["GET"]
    )
    def get_live_investigation(run_id):
        store = InvestigationStore(
            app.config.get(
                "INVESTIGATION_DATABASE",
                "data/proofloop_investigations.sqlite3"
            )
        )
        result = store.get_run(run_id)
        if result is None:
            return jsonify({"error": "Investigation not found"}), 404
        return jsonify(result), 200

    @app.route("/live-agent-activity", methods=["GET"])
    def live_agent_activity():
        from flask import render_template
        return render_template("live_agent_activity.html")

    @app.route("/", methods=["GET"])
    def home():
        from flask import render_template
        return render_template("index.html")

    @app.route("/dashboard", methods=["GET"])
    def dashboard():
        from flask import render_template
        return render_template("dashboard.html")

    configure_security(app)
    return app


app = create_app()


@app.route("/api/v1/ai-reasoning", methods=["POST"])
def ai_reasoning():
    from flask import request, jsonify
    from backend.agents.multi_agent_reasoning import MultiAgentReasoningAgent

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON object required"}), 400

    try:
        result = MultiAgentReasoningAgent().run(
            data.get("claims"),
            data.get("evidence")
        )
        return jsonify(result), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        return jsonify({"error": "AI reasoning request failed"}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
