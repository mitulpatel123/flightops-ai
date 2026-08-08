# Architecture

## Current milestone

The API uses a deliberately small layered design:

1. FastAPI validates requests and exposes OpenAPI documentation.
2. `OperationsService` holds application behavior.
3. `EventRepository` isolates persistence and enforces event idempotency with a unique key.
4. The risk engine produces a transparent baseline score and factor explanations.
5. Service metrics record created events, deduplicated events, summary requests, and risk requests.

SQLite keeps the first milestone reproducible. The repository boundary allows a later PostgreSQL implementation without rewriting the API or domain logic.

## Reliability decisions

- Event identifiers are unique, so producer retries do not duplicate data.
- All event timestamps must include a timezone and are normalized to UTC.
- Validation limits prevent impossible or unbounded input values.
- The latest event drives the current risk score.
- Risk output includes factor contributions and a model version.
- Tests cover idempotency, validation, missing resources, scoring, summary counts, and metrics.

## Planned production evolution

```text
Public data sources
      |
Ingestion worker -> Queue / retry / dead-letter handling
      |
PostgreSQL + object storage -> Feature pipeline -> Versioned model
      |                                           |
FastAPI + cache ----------------------------> Evaluation store
      |
React operations dashboard + incident assistant
      |
Metrics, traces, logs, SLOs, load tests
```

Each future component must include an acceptance test and evidence report before it is listed as a completed skill.
