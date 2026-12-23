import json
import tempfile
from pathlib import Path

from backend.app import create_app


def show(title, data):
    print(f"\n{'=' * 60}")
    print(title)
    print('=' * 60)
    print(json.dumps(data, indent=2, ensure_ascii=False))


def main():
    with tempfile.TemporaryDirectory(prefix="proofloop_demo_") as directory:
        root = Path(directory)

        app = create_app({
            "TESTING": True,
            "DATABASE": str(root / "cases.sqlite3"),
            "INVESTIGATION_DATABASE": str(root / "investigations.sqlite3"),
            "PROOFLOOP_SECURITY_TEST_BYPASS": True,
        })

        payload = {
            "request": {
                "description": (
                    "I purchased a laptop online, but it arrived damaged. "
                    "I want a refund."
                )
            },
            "case": {},
            "evidence": [
                {
                    "evidence_id": "payment_record",
                    "status": "accepted",
                    "content": "Payment was completed successfully."
                },
                {
                    "evidence_id": "order_record",
                    "status": "accepted",
                    "content": "The laptop order is confirmed."
                },
                {
                    "evidence_id": "refund_policy",
                    "status": "accepted",
                    "content": (
                        "The refund policy allows a refund for a damaged laptop."
                    )
                },
                {
                    "evidence_id": "delivery_status",
                    "status": "accepted",
                    "content": "The customer received a damaged laptop."
                },
            ],
            "facts": {
                "purchase_age_days": 3,
                "proof_of_purchase": True,
                "item_condition": "damaged",
            },
        }

        with app.test_client() as client:
            print("\nPROOFLOOP | END-TO-END DEMONSTRATION")
            print("Scenario: Damaged laptop refund investigation")

            response = client.post(
                "/api/v1/persistent-investigations",
                json=payload,
            )

            if response.status_code != 201:
                show("INVESTIGATION CREATION FAILED", {
                    "http_status": response.status_code,
                    "response": response.get_data(as_text=True),
                })
                raise SystemExit("Demo failed.")

            result = response.get_json() or {}
            saved_run = result.get("run", {})

            if not isinstance(saved_run, dict):
                raise SystemExit(
                    "Unexpected API response: 'run' is not an object."
                )

            run_id = saved_run.get("run_id")

            if not run_id:
                show("UNEXPECTED INVESTIGATION RESPONSE", result)
                raise SystemExit("Investigation ID missing from run object.")

            report_summary = saved_run.get("report", {})

            show("1. INVESTIGATION CREATED", {
                "http_status": response.status_code,
                "run_id": run_id,
                "status": saved_run.get("status"),
                "human_approval_required": report_summary.get(
                    "human_approval_required"
                ),
                "integrity": result.get("integrity"),
            })

            detail_response = client.get(
                f"/api/v1/persistent-investigations/{run_id}"
            )

            if detail_response.status_code != 200:
                raise SystemExit("Could not retrieve investigation details.")

            detail = detail_response.get_json()
            report = detail.get("report", {})

            show("2. INVESTIGATION REPORT", report)

            if report.get("status") == "escalated":
                if not report.get("approval_blocked"):
                    raise SystemExit(
                        "Demo failed: escalation did not block approval."
                    )
                print("\\nEscalation correctly detected. Approval is blocked.")
            elif report.get("status") == "ready_for_human_decision":
                if report.get("approval_blocked"):
                    raise SystemExit(
                        "Demo failed: approval is unexpectedly blocked."
                    )
                print("\\nInvestigation is ready for human decision.")
            else:
                raise SystemExit(
                    f"Demo failed: unexpected investigation status: "
                    f"{report.get('status')}"
                )

            trace_response = client.get(
                f"/api/v1/persistent-investigations/{run_id}/traceability"
            )

            if trace_response.status_code != 200:
                raise SystemExit("Traceability request failed.")

            trace = trace_response.get_json()

            show("3. EVIDENCE TRACEABILITY", {
                "traceability": trace.get("traceability"),
                "chain_integrity": trace.get("chain_integrity"),
                "human_approval_required": trace.get(
                    "human_approval_required"
                ),
            })

            verify_response = client.get(
                f"/api/v1/persistent-investigations/{run_id}/verify"
            )

            if verify_response.status_code != 200:
                raise SystemExit("Proof-ledger verification request failed.")

            verification = verify_response.get_json()

            show("4. PROOF LEDGER VERIFICATION", verification)

            if verification.get("valid") is not True:
                raise SystemExit("Proof-ledger integrity check failed.")

            if trace.get("human_approval_required") is not True:
                raise SystemExit(
                    "Expected human approval requirement was not reported."
                )

            print("\n" + "=" * 60)
            print("DEMO COMPLETED SUCCESSFULLY")
            print("Investigation created.")
            print("Traceability report retrieved.")
            print("Human approval requirement confirmed.")
            print("Proof ledger verified.")
            print("No real refund was executed.")
            print("=" * 60)


if __name__ == "__main__":
    main()
