from app.db import EventRepository
from app.models import DelayRisk, FlightEvent, OperationsSummary, StoredFlightEvent
from app.risk import calculate_delay_risk


class FlightNotFoundError(LookupError):
    pass


class OperationsService:
    def __init__(self, repository: EventRepository, high_risk_threshold: float = 0.70):
        self.repository = repository
        self.high_risk_threshold = high_risk_threshold

    def ingest(self, event: FlightEvent) -> tuple[bool, StoredFlightEvent]:
        return self.repository.insert(event)

    def risk_for(self, flight_id: str) -> DelayRisk:
        event = self.repository.get_latest_for_flight(flight_id)
        if event is None:
            raise FlightNotFoundError(flight_id)
        return calculate_delay_risk(event)

    def summary(self) -> OperationsSummary:
        counts = self.repository.counts()
        high_risk = sum(
            calculate_delay_risk(event).score >= self.high_risk_threshold
            for event in self.repository.all_latest_flights()
        )
        return OperationsSummary(**counts, high_risk_flights=high_risk)
