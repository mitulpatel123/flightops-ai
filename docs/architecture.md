# Architecture

## Current milestone

The API uses a deliberately small layered design:

```mermaid
flowchart TB
    P["Flight event producer"] -->|"POST /v1/events"| API["FastAPI boundary"]
    API -->|"validated FlightEvent"| SVC["OperationsService"]
    SVC --> REPO["EventRepository"]
    REPO --> DB[("SQLite")]
    SVC --> RISK["Risk engine"]
    RISK -->|"score + factors + version"| API
    API --> METRICS["Prometheus-compatible counters"]
```

1. FastAPI validates requests and exposes OpenAPI documentation.
2. `OperationsService` holds application behavior.
3. `EventRepository` isolates persistence and enforces event idempotency with a unique key.
4. The risk engine produces a transparent baseline score and factor explanations.
5. Service metrics record created events, deduplicated events, summary requests, and risk requests.

SQLite keeps the first milestone reproducible. The repository boundary allows a later PostgreSQL implementation without rewriting the API or domain logic.

For the serverless demo, SQLite is created under `/tmp`, which is writable but ephemeral. This is deliberate demo infrastructure, not a claim of durable cloud persistence.

## Reliability decisions

- Event identifiers are unique, so producer retries do not duplicate data.
- All event timestamps must include a timezone and are normalized to UTC.
- Validation limits prevent impossible or unbounded input values.
- The latest event drives the current risk score.
- Risk output includes factor contributions and a model version.
- Tests cover idempotency, validation, missing resources, scoring, summary counts, and metrics.

## Planned production evolution

```mermaid
flowchart TB
    D["Public aviation + weather data"] --> W["Ingestion workers"]
    W --> Q["Queue + retries + dead-letter handling"]
    Q --> PG[("PostgreSQL")]
    Q --> OBJ[("Object storage")]
    PG --> F["Feature pipeline"]
    OBJ --> F
    F --> MODEL["Versioned delay model"]
    MODEL --> EVAL["Evaluation store"]
    PG --> API["FastAPI + cache"]
    MODEL --> API
    API --> UI["React operations dashboard"]
    API --> ASSIST["Cited incident assistant"]
    API --> OBS["Metrics + traces + logs + SLOs"]
```

Each future component must include an acceptance test and evidence report before it is listed as a completed skill.
