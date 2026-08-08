import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.models import FlightEvent, StoredFlightEvent


class EventRepository:
    def __init__(self, database_path: str):
        self.database_path = database_path

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS flight_events (
                    event_id TEXT PRIMARY KEY,
                    flight_id TEXT NOT NULL,
                    airline TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    departure_delay_minutes INTEGER NOT NULL,
                    weather_severity REAL NOT NULL,
                    airport_congestion REAL NOT NULL,
                    aircraft_turnaround_minutes INTEGER NOT NULL,
                    stored_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_events_flight_observed ON flight_events(flight_id, observed_at DESC)"
            )

    def insert(self, event: FlightEvent) -> tuple[bool, StoredFlightEvent]:
        stored_at = datetime.now(timezone.utc)
        values = event.model_dump(mode="json")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO flight_events (
                    event_id, flight_id, airline, origin, destination, event_type,
                    observed_at, departure_delay_minutes, weather_severity,
                    airport_congestion, aircraft_turnaround_minutes, stored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    values["event_id"],
                    values["flight_id"],
                    values["airline"],
                    values["origin"],
                    values["destination"],
                    values["event_type"],
                    values["observed_at"],
                    values["departure_delay_minutes"],
                    values["weather_severity"],
                    values["airport_congestion"],
                    values["aircraft_turnaround_minutes"],
                    stored_at.isoformat(),
                ),
            )
            created = cursor.rowcount == 1
        saved = self.get_by_event_id(event.event_id)
        if saved is None:
            raise RuntimeError("event was not persisted")
        return created, saved

    def get_by_event_id(self, event_id: str) -> StoredFlightEvent | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM flight_events WHERE event_id = ?", (event_id,)
            ).fetchone()
        return self._to_model(row) if row else None

    def get_latest_for_flight(self, flight_id: str) -> StoredFlightEvent | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM flight_events
                WHERE flight_id = ?
                ORDER BY observed_at DESC, stored_at DESC
                LIMIT 1
                """,
                (flight_id,),
            ).fetchone()
        return self._to_model(row) if row else None

    def all_latest_flights(self) -> list[StoredFlightEvent]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT e.* FROM flight_events e
                INNER JOIN (
                    SELECT flight_id, MAX(observed_at) AS latest
                    FROM flight_events GROUP BY flight_id
                ) x ON e.flight_id = x.flight_id AND e.observed_at = x.latest
                ORDER BY e.flight_id
                """
            ).fetchall()
        return [self._to_model(row) for row in rows]

    def counts(self) -> dict[str, int]:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total_events,
                       COUNT(DISTINCT flight_id) AS distinct_flights,
                       SUM(CASE WHEN event_type = 'delayed' THEN 1 ELSE 0 END) AS delayed_events,
                       SUM(CASE WHEN event_type = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_events
                FROM flight_events
                """
            ).fetchone()
        return {key: int(row[key] or 0) for key in row.keys()}

    @staticmethod
    def _to_model(row: sqlite3.Row) -> StoredFlightEvent:
        return StoredFlightEvent(**dict(row))
