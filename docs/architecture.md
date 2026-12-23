# PROOFLOOP Architecture

## Investigation flow

1. Intake classifies the submitted incident and identifies required evidence.
2. Evidence Intelligence analyses supplied claims against evidence. Local fallback uses text matching and does not establish truth.
3. Multi-Agent Reasoning makes separate investigator and adversarial-reviewer model calls when cloud AI is configured.
4. Adversarial Verification independently applies local text and negation heuristics to the original claims and evidence. It is not an AI model and does not authenticate documents.
5. Challenge checks required evidence, review status, confidence, and human-review flags.
6. Policy checks the supplied case facts against the configured demonstration policy.
7. The investigation report records stages, findings, evidence references, and escalation flags.
8. A human must make the decision before any action is attempted.
9. Execution and verification are separate simulated workflows. They do not move money or confirm a real bank transaction.

## AI fallback

If cloud AI is unavailable, the multi-agent stage reports `ai_unavailable` in fallback mode. This is not treated as a successful AI review. The report requires human attention.

## Evidence limitations

Text overlap, model reasoning, and evidence references cannot prove that a document is authentic or that a claim is true. Source metadata completeness is not source verification.

## Proof ledger

Persistent investigation events are stored in SQLite and linked with hashes. This helps detect changes to the recorded chain, but it is not protection against an attacker who can rewrite the database and recompute the hashes. The chain is not externally anchored.

## Security and deployment

Configure API authentication and API keys before exposing the service beyond a trusted local development environment. Rate limits are process-local. Production deployment also requires HTTPS, secure secret storage, monitoring, backups, and operational access controls.

## Demo scope

The refund workflow is a demonstration. It does not connect to a payment processor, issue real refunds, or verify real-world payment settlement.
