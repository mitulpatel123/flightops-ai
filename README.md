# FlightOps AI

[![CI](https://github.com/mitulpatel123/flightops-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mitulpatel123/flightops-ai/actions/workflows/ci.yml)
[![Live API](https://img.shields.io/badge/Live_API-Open_Docs-000000?logo=vercel&logoColor=white)](https://flightops-ai-mu.vercel.app/docs)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.133-009688?logo=fastapi&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**An airline-operations intelligence API that turns live flight events into explainable delay-risk signals.**

FlightOps AI is a tested vertical slice of an operations platform: it accepts retry-safe flight events, persists them, scores operational risk, explains every score, and exposes summaries and service metrics. It is intentionally small enough to understand in minutes while demonstrating the engineering decisions needed to evolve it into a cloud data and ML system.

**Live demo:** [Open the interactive API documentation](https://flightops-ai-mu.vercel.app/docs) or check the [health endpoint](https://flightops-ai-mu.vercel.app/health). The serverless demo uses ephemeral storage; see the documented limitations below.

## What it demonstrates

| Area | Evidence in this repository |
| --- | --- |
| Backend engineering | Typed FastAPI routes, validation, layered service/repository design, OpenAPI docs |
| Data engineering | Normalized UTC events, indexed SQLite persistence, latest-event queries, aggregate summaries |
| Reliability | Idempotent writes, bounded inputs, typed 404s, health endpoint, retry-safe behavior |
| Explainable AI | Versioned baseline risk score with per-factor contributions—clearly identified as rules, not a trained model |
| Observability | Prometheus-compatible request and ingestion counters |
| Cloud delivery | Non-root Docker image, Compose setup, Vercel entrypoint, automated GitHub Actions tests |

### At a glance

- **5 operational endpoints** for ingestion, risk, summaries, health, and metrics
- **4 scored risk signals** plus an explicit cancellation adjustment
- **Idempotency by event ID**, so producer retries do not duplicate records
- **6 automated tests** covering API behavior, validation, scoring, summaries, and metrics
- **One-command local start** with Docker Compose

## Two-minute recruiter tour

1. Read the [risk engine](app/risk.py) to see transparent feature contributions and model versioning.
2. Read the [API test](tests/test_api.py) to see idempotency, validation, risk, summaries, and metrics working together.
3. Read the [architecture notes](docs/architecture.md) for current tradeoffs and the production evolution path.
4. Open the [live API explorer](https://flightops-ai-mu.vercel.app/docs) to exercise every endpoint without local setup.

## Architecture

```mermaid
flowchart LR
    C["Client or event producer"] --> A["FastAPI + Pydantic validation"]
    A --> S["Operations service"]
    S --> R["SQLite event repository"]
    S --> E["Explainable risk engine"]
    A --> M["Service metrics"]
    R --> Q["Operational summary"]
    E --> O["Risk score + factor explanations"]
```

The repository boundary keeps persistence replaceable. SQLite makes the demo reproducible with zero infrastructure; PostgreSQL is the planned durable production store. See [docs/architecture.md](docs/architecture.md) and [ADR 0001](docs/adr/0001-start-with-a-tested-vertical-slice.md).

## Run it locally

Requirements: Python 3.11+

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Then open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). The base URL redirects there automatically.

Docker alternative:

```bash
docker compose up --build
```

## Try the end-to-end flow

Ingest a delayed flight event:

```bash
curl -X POST http://127.0.0.1:8000/v1/events \
  -H 'content-type: application/json' \
  -d @data/sample_event.json
```

Request its explainable risk score:

```bash
curl http://127.0.0.1:8000/v1/flights/DL123/risk
```

```json
{
  "flight_id": "DL123",
  "score": 0.836,
  "level": "high",
  "factors": [
    {"name": "departure_delay", "contribution": 0.4, "explanation": "120 recorded delay minutes"},
    {"name": "weather", "contribution": 0.24, "explanation": "Weather severity is 0.80 on a 0–1 scale"},
    {"name": "airport_congestion", "contribution": 0.14, "explanation": "Airport congestion is 0.70 on a 0–1 scale"},
    {"name": "turnaround_pressure", "contribution": 0.056, "explanation": "Aircraft turnaround is 20 minutes"}
  ],
  "model_version": "baseline-rules-v1"
}
```

Inspect the operations view and service counters:

```bash
curl http://127.0.0.1:8000/v1/operations/summary
curl http://127.0.0.1:8000/metrics
```

Posting the same `event_id` again returns `200` with `"created": false`; the database keeps one event. That makes upstream retries safe.

## API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service readiness and version |
| `POST` | `/v1/events` | Validate and idempotently store a flight event |
| `GET` | `/v1/flights/{flight_id}/risk` | Score the latest event and explain each contribution |
| `GET` | `/v1/operations/summary` | Return fleet-level event and high-risk counts |
| `GET` | `/metrics` | Export Prometheus-compatible counters |

## Quality checks

```bash
python -m pytest
```

GitHub Actions installs the project in a clean Python 3.12 runner and executes the same suite on every push and pull request.

## Decisions and honest limitations

- The current score is a deterministic, versioned baseline—not a trained ML model. This makes the behavior testable and gives a future model a measurable benchmark.
- SQLite is appropriate for a local demonstration. On Vercel it uses ephemeral `/tmp` storage, so the public demo is not a durable system of record.
- Metrics are process-local. A production deployment would export them to managed observability infrastructure.
- Authentication, rate limiting, a durable event queue, and infrastructure-as-code belong in a later production milestone.

## Roadmap

- [x] Idempotent event ingestion
- [x] Explainable baseline risk scoring
- [x] Operational summary endpoint
- [x] Health and service metrics
- [x] Automated API and domain tests
- [x] Docker packaging and CI
- [ ] PostgreSQL migrations and query-performance evidence
- [ ] React + TypeScript operations dashboard
- [ ] Versioned delay-prediction model with an evaluation report
- [ ] Queue, retries, caching, and failure-injection tests
- [ ] Evaluated incident/runbook assistant with citations
- [ ] AWS deployment with Terraform and a cost estimate
- [ ] Load-test report, SLO, and incident write-up

The trained-model milestone is specified in [Issue #2](https://github.com/mitulpatel123/flightops-ai/issues/2) and begins with a leakage-resistant [data contract](docs/ml/data-contract.md).

## Project integrity

This is original work. External datasets and libraries will be documented with their sources and licenses. Future capabilities are listed as roadmap items instead of being presented as finished work.

## License

MIT License. See [LICENSE](LICENSE).
