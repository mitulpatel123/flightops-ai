from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.models import ModelPrediction, ScheduledFlight


MODEL_PATH = Path(__file__).resolve().parent.parent / "artifacts" / "models" / "delay-logistic-v1.json"


class PortableLogisticModel:
    """Small, inspectable JSON logistic model with no pickle execution risk."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.threshold = float(payload["threshold"])
        self.version = str(payload["model_version"])

    @classmethod
    def from_path(cls, path: Path = MODEL_PATH) -> "PortableLogisticModel":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def predict(self, flight: ScheduledFlight) -> ModelPrediction:
        values = _model_values(flight)
        linear = float(self.payload["intercept"])

        numeric = self.payload["numeric"]
        for name, value in values.items():
            if name not in numeric:
                continue
            spec = numeric[name]
            scale = float(spec["scale"]) or 1.0
            standardized = (float(value) - float(spec["mean"])) / scale
            linear += standardized * float(spec["coefficient"])

        categorical = self.payload["categorical"]
        for name in ("Reporting_Airline", "Origin", "Dest"):
            category = str(values[name])
            linear += float(categorical[name].get(category, 0.0))

        probability = 1.0 / (1.0 + math.exp(-max(-35.0, min(35.0, linear))))
        probability = round(probability, 4)
        return ModelPrediction(
            probability=probability,
            predicted_delayed=probability >= self.threshold,
            threshold=self.threshold,
            model_version=self.version,
            caveat="Retrospective BTS schedule-data estimate; not a live operational guarantee.",
        )

    def metadata(self) -> dict[str, Any]:
        return {
            "model_version": self.version,
            "prediction_time": self.payload["prediction_time"],
            "threshold": self.threshold,
            "trained_at": self.payload["trained_at"],
            "data_manifest_sha256": self.payload["data_manifest_sha256"],
            "test_metrics": self.payload["test_metrics"],
            "limitations": self.payload["limitations"],
        }


def _model_values(flight: ScheduledFlight) -> dict[str, float | str]:
    hour = flight.crs_departure_time // 100
    angle = 2.0 * math.pi * hour / 24.0
    return {
        "Month": float(flight.flight_date.month),
        "DayOfWeek": float(flight.flight_date.isoweekday()),
        "DepHourSin": math.sin(angle),
        "DepHourCos": math.cos(angle),
        "CRSElapsedTime": float(flight.crs_elapsed_time),
        "Distance": float(flight.distance),
        "DistanceGroup": float(flight.distance_group),
        "Reporting_Airline": flight.reporting_airline,
        "Origin": flight.origin,
        "Dest": flight.destination,
    }


@lru_cache(maxsize=1)
def get_delay_model() -> PortableLogisticModel:
    return PortableLogisticModel.from_path()
