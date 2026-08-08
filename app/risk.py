from app.models import DelayRisk, FlightEvent, RiskFactor


def calculate_delay_risk(event: FlightEvent) -> DelayRisk:
    """Return a transparent baseline score; this is not a trained ML model."""

    delay_component = min(event.departure_delay_minutes / 120.0, 1.0) * 0.40
    weather_component = event.weather_severity * 0.30
    congestion_component = event.airport_congestion * 0.20
    turnaround_pressure = max(0.0, (45 - event.aircraft_turnaround_minutes) / 45.0) * 0.10
    cancellation_component = 0.35 if event.event_type == "cancelled" else 0.0

    score = min(
        1.0,
        delay_component
        + weather_component
        + congestion_component
        + turnaround_pressure
        + cancellation_component,
    )
    score = round(score, 3)
    level = "high" if score >= 0.70 else "medium" if score >= 0.35 else "low"

    factors = [
        RiskFactor(
            name="departure_delay",
            contribution=round(delay_component, 3),
            explanation=f"{event.departure_delay_minutes} recorded delay minutes",
        ),
        RiskFactor(
            name="weather",
            contribution=round(weather_component, 3),
            explanation=f"Weather severity is {event.weather_severity:.2f} on a 0–1 scale",
        ),
        RiskFactor(
            name="airport_congestion",
            contribution=round(congestion_component, 3),
            explanation=f"Airport congestion is {event.airport_congestion:.2f} on a 0–1 scale",
        ),
        RiskFactor(
            name="turnaround_pressure",
            contribution=round(turnaround_pressure, 3),
            explanation=f"Aircraft turnaround is {event.aircraft_turnaround_minutes} minutes",
        ),
    ]
    if cancellation_component:
        factors.append(
            RiskFactor(
                name="cancellation",
                contribution=cancellation_component,
                explanation="The latest event reports a cancellation",
            )
        )

    return DelayRisk(flight_id=event.flight_id, score=score, level=level, factors=factors)
