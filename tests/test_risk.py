from app.models import FlightEvent
from app.risk import calculate_delay_risk


def test_low_risk_flight() -> None:
    risk = calculate_delay_risk(
        FlightEvent(
            event_id="evt-low",
            flight_id="DL100",
            airline="Delta Air Lines",
            origin="iad",
            destination="atl",
            event_type="scheduled",
            departure_delay_minutes=0,
            weather_severity=0.1,
            airport_congestion=0.1,
            aircraft_turnaround_minutes=70,
        )
    )
    assert risk.level == "low"
    assert risk.score == 0.05


def test_high_risk_flight_has_explanations() -> None:
    risk = calculate_delay_risk(
        FlightEvent(
            event_id="evt-high",
            flight_id="DL200",
            airline="Delta Air Lines",
            origin="ATL",
            destination="JFK",
            event_type="delayed",
            departure_delay_minutes=120,
            weather_severity=0.8,
            airport_congestion=0.7,
            aircraft_turnaround_minutes=20,
        )
    )
    assert risk.level == "high"
    assert risk.score >= 0.8
    assert {factor.name for factor in risk.factors} == {
        "departure_delay",
        "weather",
        "airport_congestion",
        "turnaround_pressure",
    }
