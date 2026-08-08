# ADR 0001: Start with a tested vertical slice

- Status: Accepted
- Date: 2026-08-08

## Context

The target roles value ownership and shipped systems. A broad repository containing unconnected frameworks would not prove that the system works.

## Decision

Build one end-to-end API path first: validated input, idempotent persistence, explainable risk logic, operational output, metrics, tests, Docker, and CI.

Use SQLite for the first local milestone. Keep persistence behind a repository boundary so PostgreSQL can replace it without changing route contracts or domain behavior.

## Consequences

- The project is runnable and testable immediately.
- Current claims remain narrow and accurate.
- PostgreSQL, React, AWS, Terraform, queues, and trained ML remain explicit future milestones.
- The next architectural decision will compare PostgreSQL migration strategies and indexing evidence.
