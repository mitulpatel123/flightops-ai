import os
from collections import Counter
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.responses import RedirectResponse

from app.db import EventRepository
from app.ml_model import get_delay_model
from app.models import (
    DelayRisk,
    FlightEvent,
    IngestResponse,
    ModelPrediction,
    OperationsSummary,
    ScheduledFlight,
)
from app.service import FlightNotFoundError, OperationsService


class ServiceMetrics:
    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()
        self._lock = Lock()

    def increment(self, key: str) -> None:
        with self._lock:
            self._counts[key] += 1

    def render(self) -> str:
        with self._lock:
            rows = [f"flightops_{key}_total {value}" for key, value in sorted(self._counts.items())]
        return "\n".join(rows) + ("\n" if rows else "")


def create_app(database_path: str | None = None) -> FastAPI:
    default_path = "/tmp/flightops.db" if os.getenv("VERCEL") else "flightops.db"
    resolved_path = database_path or os.getenv("FLIGHTOPS_DB_PATH", default_path)
    threshold = float(os.getenv("FLIGHTOPS_HIGH_RISK_THRESHOLD", "0.70"))
    repository = EventRepository(resolved_path)
    service = OperationsService(repository, threshold)
    metrics = ServiceMetrics()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repository.initialize()
        yield

    api = FastAPI(
        title="FlightOps AI",
        version="0.2.0",
        description="Airline operations ingestion, explainable risk, and evaluated T-24h delay prediction API.",
        lifespan=lifespan,
    )

    @api.get("/", include_in_schema=False)
    def index() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.2.0"}

    @api.post("/v1/events", response_model=IngestResponse, status_code=status.HTTP_201_CREATED)
    def ingest_event(event: FlightEvent, response: Response) -> IngestResponse:
        created, stored = service.ingest(event)
        metrics.increment("events_created" if created else "events_deduplicated")
        if not created:
            response.status_code = status.HTTP_200_OK
        return IngestResponse(created=created, event=stored)

    @api.get("/v1/flights/{flight_id}/risk", response_model=DelayRisk)
    def get_risk(flight_id: str) -> DelayRisk:
        try:
            result = service.risk_for(flight_id)
        except FlightNotFoundError as error:
            metrics.increment("risk_not_found")
            raise HTTPException(status_code=404, detail="flight not found") from error
        metrics.increment("risk_requests")
        return result

    @api.get("/v1/operations/summary", response_model=OperationsSummary)
    def get_summary() -> OperationsSummary:
        metrics.increment("summary_requests")
        return service.summary()

    @api.post("/v1/predictions/delay", response_model=ModelPrediction)
    def predict_delay(flight: ScheduledFlight) -> ModelPrediction:
        metrics.increment("delay_predictions")
        return get_delay_model().predict(flight)

    @api.get("/v1/models/delay/metadata")
    def delay_model_metadata() -> dict:
        return get_delay_model().metadata()

    @api.get("/metrics", response_class=Response)
    def get_metrics() -> Response:
        return Response(metrics.render(), media_type="text/plain; version=0.0.4")

    return api


app = create_app()
