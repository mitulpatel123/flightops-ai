# FlightOps AI

FlightOps AI is an original airline-operations intelligence project designed to demonstrate production-minded backend, data, cloud, and AI/ML engineering skills.

The current milestone is a tested API that:

- ingests flight-operation events idempotently;
- stores events in SQLite for a zero-setup local demo;
- calculates an explainable delay-risk score;
- returns an operational summary;
- exposes lightweight service metrics;
- runs locally or in Docker; and
- passes automated tests in CI.

This repository intentionally starts with a small, working vertical slice. PostgreSQL, the React dashboard, model training, evaluated retrieval, AWS/Terraform deployment, load tests, and observability integrations are tracked as later milestones—not claimed as completed work.

## Why this project

Current internship postings repeatedly ask for shipped projects, Python, APIs, SQL, distributed/cloud concepts, testing, reliability, TypeScript, and disciplined AI use. FlightOps AI connects those requirements to a real operational domain instead of presenting another tutorial clone.

## Quick start

Requirements: Python 3.11+

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the API explorer.

Run tests:

```bash
pip install -r requirements-dev.txt
pytest
```

Docker:

```bash
docker compose up --build
```

## Example

```bash
curl -X POST http://127.0.0.1:8000/v1/events \
  -H 'content-type: application/json' \
  -d @data/sample_event.json

curl http://127.0.0.1:8000/v1/flights/DL123/risk
curl http://127.0.0.1:8000/v1/operations/summary
```

Posting the same `event_id` again is safe: the API returns the existing event instead of inserting a duplicate.

## Architecture

```text
Client -> FastAPI routes -> Operations service -> SQLite repository
                         -> Explainable risk engine
                         -> In-memory service metrics
```

See [docs/architecture.md](docs/architecture.md) and [docs/adr/0001-start-with-a-tested-vertical-slice.md](docs/adr/0001-start-with-a-tested-vertical-slice.md).

## Roadmap

- [x] Idempotent event ingestion
- [x] Explainable baseline risk scoring
- [x] Operational summary endpoint
- [x] Health and service metrics
- [x] Unit and API tests
- [x] Docker and CI
- [ ] PostgreSQL migrations and query-performance evidence
- [ ] React + TypeScript operations dashboard
- [ ] Versioned delay-prediction model with evaluation report
- [ ] Queue, retry, caching, and failure-injection tests
- [ ] Evaluated incident/runbook assistant with citations
- [ ] AWS deployment with Terraform and cost estimate
- [ ] Load-test report, SLO, and incident write-up

## Integrity

This project is original work. External datasets and libraries will be documented with their licenses and sources. No third-party repository is being copied and cosmetically rebranded.

## License

MIT License. See [LICENSE](LICENSE).
