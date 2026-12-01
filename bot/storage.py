"""Bookings in a JSON file (enough for a demo; swap for a database or calendar API in production)."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class Booking:
    user_id: int
    name: str
    phone: str
    service: str
    day: str      # ISO date
    time: str     # HH:MM
    created: str = ""

    @property
    def slot(self) -> str:
        return f"{self.day} {self.time}"


class BookingStore:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()

    def _read(self) -> list[dict]:
        if not self._path.exists():
            return []
        return json.loads(self._path.read_text(encoding="utf-8") or "[]")

    def all(self) -> list[Booking]:
        with self._lock:
            return [Booking(**row) for row in self._read()]

    def taken(self) -> set[str]:
        return {b.slot for b in self.all()}

    def add(self, booking: Booking) -> bool:
        """Saves the booking. False if someone took that slot first."""
        with self._lock:
            rows = self._read()
            if any(f"{r['day']} {r['time']}" == booking.slot for r in rows):
                return False
            booking.created = booking.created or datetime.now().isoformat(timespec="seconds")
            rows.append(asdict(booking))
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
            return True
