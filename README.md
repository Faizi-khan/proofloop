# PROOFLOOP

A local incident investigation and evidence management API.

## Features
- Incident classification
- Confidence scoring
- Human-review flags
- Evidence requirements
- Persistent SQLite case storage
- Case listing and retrieval
- Investigation statistics
- Automated testing

## Setup

    python -m pip install flask pytest
    source .venv/bin/activate
    python -m pytest -v
    python -m backend.app

## API

GET /health

POST /api/v1/investigate

GET /api/v1/cases

GET /api/v1/cases/<case_id>

GET /api/v1/stats

The current classification engine is rule-based.
It does not independently verify evidence or make
real-world refund decisions.

## Live Agent Activity

Open `/live-agent-activity` to inspect recorded investigation runs.
The page displays completed agent stages, their outputs, investigation
status, and proof-ledger events. It is a read-only viewer.

Start a live investigation through `POST /api/v1/live-investigations`.
Its stages are recorded as the investigation runs. The activity viewer
does not provide evidence submission, approval, or action execution.

The live worker runs in the web process. On free hosting, a restart or
instance sleep can interrupt an active run.
