# DeskPilot AI

DeskPilot AI is an IT service desk triage and resolution assistant built with Flask, SQLAlchemy, Pydantic, and OpenAI-hosted model inference.

## Implemented capabilities

- Deterministic category, priority, and route classification
- Keyword-based runbook retrieval with explicit runbook citations
- Read-only VPN and email service-status lookup
- OpenAI structured generation for summaries and recommendations
- Explicit errors when the OpenAI API key is missing or a model response is invalid
- Pydantic validation of model output
- SQLite persistence for tickets and audit entries
- Human review overrides for route and status
- Basic email, phone, and IP redaction
- Browser UI and JSON API
- Responsive reviewer workspace with real-data dashboard, ticket inbox, non-persisting scenario lab, runbook library, deterministic evaluation, and audit history

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your OpenAI API key to .env
python run.py
```

Open http://localhost:5020.

Every triage and scenario analysis request requires `OPENAI_API_KEY` and sends the redacted ticket text to OpenAI for inference. API usage may incur charges. Python still controls category, priority, routing, retrieval, and tool execution.

The dashboard and queue are populated from SQLite. The Knowledge Base reads the same static runbooks used by triage; reviewer decisions update ticket status/route and append audit entries. Scenario dry runs use the normal agent without saving tickets. Evaluation displays the five checked-in deterministic rule cases; it does not measure LLM quality.

## Docker

```bash
docker compose up --build
```

Docker Compose reads `OPENAI_API_KEY` from `.env`; set it before starting the app.

## Test

```bash
pytest -q
python evaluate.py
```

Deterministic routing evaluation (`python evaluate.py`) does not call OpenAI. The application itself has no offline or local-model inference mode.
