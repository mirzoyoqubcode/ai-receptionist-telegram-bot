"""The clinic's knowledge file: the full text for the AI, plus the parts the bot uses without AI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Service:
    name: str
    price: str
    duration: str


@dataclass(frozen=True)
class Knowledge:
    text: str
    name: str
    services: tuple[Service, ...]
    hours: str
    address: str
    phone: str

    @property
    def price_list(self) -> str:
        lines = [f"{s.name}: {s.price} ({s.duration})" for s in self.services]
        return "Prices\n\n" + "\n".join(lines)

    @property
    def contact_card(self) -> str:
        return f"{self.name}\n\nAddress: {self.address}\nPhone: {self.phone}\nHours: {self.hours}"


def _field(text: str, label: str) -> str:
    m = re.search(rf"^- {re.escape(label)}:\s*(.+)$", text, re.MULTILINE)
    if not m:
        raise ValueError(f"Knowledge file has no '- {label}:' line")
    return m.group(1).strip()


def _services(text: str) -> tuple[Service, ...]:
    section = text.split("## Services and prices", 1)
    if len(section) < 2:
        raise ValueError("Knowledge file has no '## Services and prices' section")
    rows = []
    for line in section[1].splitlines():
        if line.startswith("## "):
            break
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] in ("Service", "") or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append(Service(*cells))
    if not rows:
        raise ValueError("Services table is empty")
    return tuple(rows)


def load(path: Path) -> Knowledge:
    text = path.read_text(encoding="utf-8")
    return Knowledge(
        text=text,
        name=_field(text, "Name"),
        services=_services(text),
        hours=_field(text, "Hours"),
        address=_field(text, "Address"),
        phone=_field(text, "Phone"),
    )
