from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def sample_event(event_id: str = "evt-001") -> dict:
    return {
        "event_id": event_id,
        "flight_id": "DL123",
        "airline": "Delta Air Lines",
        "origin": "iad",
        "destination": "atl",
        "event_type": "delayed",
        "observed_at": "2026-08-08T17:30:00Z",
        "departure_delay_minutes": 120,
        "weather_severity": 0.8,
        "airport_congestion": 0.7,
        "aircraft_turnaround_minutes": 20,
    }


def test_root_redirects_to_api_docs(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    with TestClient(app, follow_redirects=False) as client:
        response = client.get("/")

    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


def test_ingestion_is_idempotent_and_drives_summary(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    with TestClient(app) as client:
        first = client.post("/v1/events", json=sample_event())
        duplicate = client.post("/v1/events", json=sample_event())
        risk = client.get("/v1/flights/DL123/risk")
        summary = client.get("/v1/operations/summary")
        metrics = client.get("/metrics")

    assert first.status_code == 201
    assert first.json()["created"] is True
    assert first.json()["event"]["origin"] == "IAD"
    assert duplicate.status_code == 200
    assert duplicate.json()["created"] is False
    assert risk.status_code == 200
    assert risk.json()["level"] == "high"
    assert summary.json() == {
        "total_events": 1,
        "distinct_flights": 1,
        "delayed_events": 1,
        "cancelled_events": 0,
        "high_risk_flights": 1,
    }
    assert "flightops_events_created_total 1" in metrics.text
    assert "flightops_events_deduplicated_total 1" in metrics.text


def test_unknown_flight_returns_typed_404(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    with TestClient(app) as client:
        response = client.get("/v1/flights/UNKNOWN/risk")

    assert response.status_code == 404
    assert response.json() == {"detail": "flight not found"}


def test_validation_rejects_naive_timestamp(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    payload = sample_event()
    payload["observed_at"] = "2026-08-08T17:30:00"
    with TestClient(app) as client:
        response = client.post("/v1/events", json=payload)

    assert response.status_code == 422


def test_schedule_only_delay_prediction_is_versioned(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    payload = {
        "flight_date": "2026-08-10",
        "reporting_airline": "DL",
        "origin": "iad",
        "destination": "atl",
        "crs_departure_time": 815,
        "crs_elapsed_time": 115,
        "distance": 534,
        "distance_group": 3,
    }
    with TestClient(app) as client:
        prediction = client.post("/v1/predictions/delay", json=payload)
        metadata = client.get("/v1/models/delay/metadata")

    assert prediction.status_code == 200
    assert 0 <= prediction.json()["probability"] <= 1
    assert prediction.json()["prediction_time"] == "T-24h"
    assert prediction.json()["model_version"] == "bts-schedule-logistic-v1"
    assert metadata.status_code == 200
    assert metadata.json()["model_version"] == prediction.json()["model_version"]


def test_prediction_rejects_invalid_hhmm_time(tmp_path: Path) -> None:
    app = create_app(str(tmp_path / "test.db"))
    payload = {
        "flight_date": "2026-08-10",
        "reporting_airline": "DL",
        "origin": "IAD",
        "destination": "ATL",
        "crs_departure_time": 1265,
        "crs_elapsed_time": 115,
        "distance": 534,
        "distance_group": 3,
    }
    with TestClient(app) as client:
        response = client.post("/v1/predictions/delay", json=payload)

    assert response.status_code == 422
