"""Appointment days and times from the clinic's opening hours."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

# weekday() -> (open, last start). Sunday closed.
OPENING = {
    0: (time(8), time(17)),
    1: (time(8), time(17)),
    2: (time(8), time(17)),
    3: (time(8), time(17)),
    4: (time(8), time(17)),
    5: (time(9), time(13)),
}
STEP = timedelta(minutes=60)


def open_days(today: date, count: int = 6) -> list[date]:
    """The next `count` open days, starting tomorrow."""
    days, d = [], today
    while len(days) < count:
        d += timedelta(days=1)
        if d.weekday() in OPENING:
            days.append(d)
    return days


def free_times(day: date, taken: set[str]) -> list[str]:
    """Start times like '09:00' on `day` that nobody has booked yet."""
    if day.weekday() not in OPENING:
        return []
    start, last = OPENING[day.weekday()]
    t = datetime.combine(day, start)
    end = datetime.combine(day, last)
    out = []
    while t <= end:
        label = t.strftime("%H:%M")
        if f"{day.isoformat()} {label}" not in taken:
            out.append(label)
        t += STEP
    return out


def day_label(d: date) -> str:
    return d.strftime("%a %d %b").replace(" 0", " ")
