from uuid import uuid4
from datetime import datetime, timezone


class ExecutionAgent:

    def execute_refund(self, case_id, amount_minor, currency, idempotency_key):
        return {
            "action_id": str(uuid4()),
            "case_id": case_id,
            "action_type": "simulated_refund",
            "amount_minor": amount_minor,
            "currency": currency,
            "idempotency_key": idempotency_key,
            "execution_status": "simulated_success",
            "receipt": {
                "receipt_id": str(uuid4()),
                "reference": f"SIM-REFUND-{uuid4().hex[:12].upper()}",
                "amount_minor": amount_minor,
                "currency": currency,
                "provider": "PROOFLOOP_SIMULATOR"
            },
            "created_at": datetime.now(timezone.utc).isoformat()
        }
