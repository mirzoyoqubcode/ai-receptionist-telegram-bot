from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_chat_id: int | None
    brain: str
    model: str
    effort: str
    knowledge: Path
    data_dir: Path


def load() -> Config:
    load_dotenv(ROOT / ".env")
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN is missing. Copy .env.example to .env and paste your bot token from @BotFather.")
    admin = os.environ.get("ADMIN_CHAT_ID", "").strip()
    return Config(
        bot_token=token,
        admin_chat_id=int(admin) if admin else None,
        brain=os.environ.get("BRAIN", "auto").strip(),
        model=os.environ.get("MODEL", "claude-opus-5-5").strip(),
        effort=os.environ.get("EFFORT", "low").strip(),
        knowledge=ROOT / os.environ.get("KNOWLEDGE", "knowledge/clinic.md"),
        data_dir=ROOT / os.environ.get("DATA_DIR", "data"),
    )
