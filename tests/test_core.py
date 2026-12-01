import json
import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from bot import slots
from bot.brain import SCHEMA, ApiBrain, BrainError, Reply, SubscriptionBrain
from bot.knowledge import load
from bot.storage import Booking, BookingStore

KB = load(Path(__file__).resolve().parent.parent / "knowledge" / "clinic.md")


# ---------- knowledge ----------

def test_knowledge_reads_basics_and_prices():
    assert KB.name == "Kestrel Dental Studio"
    assert KB.phone == "(555) 014-2290 (fictional 555 number)"
    names = [s.name for s in KB.services]
    assert names[0] == "Checkup and cleaning" and "Crown" in names
    assert len(KB.services) == 8
    assert "Checkup and cleaning: $89 (45 min)" in KB.price_list


# ---------- slots ----------

def test_open_days_skip_sunday():
    saturday = date(2026, 12, 5)
    days = slots.open_days(saturday, count=3)
    assert days == [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)]


def test_free_times_respect_hours_and_bookings():
    monday, saturday, sunday = date(2026, 12, 7), date(2026, 12, 5), date(2026, 12, 6)
    assert slots.free_times(monday, set())[0] == "08:00"
    assert slots.free_times(monday, set())[-1] == "17:00"
    assert slots.free_times(saturday, set()) == ["09:00", "10:00", "11:00", "12:00", "13:00"]
    assert slots.free_times(sunday, set()) == []
    assert "09:00" not in slots.free_times(monday, {"2026-12-07 09:00"})


def test_day_label():
    assert slots.day_label(date(2026, 12, 7)) == "Mon 7 Dec"


# ---------- storage ----------

def test_store_refuses_double_booking(tmp_path):
    store = BookingStore(tmp_path / "b.json")
    first = Booking(1, "Ann Lee", "+1 555 0100", "Crown", "2026-12-07", "09:00")
    second = Booking(2, "Bo Park", "+1 555 0101", "Crown", "2026-12-07", "09:00")
    assert store.add(first) is True
    assert store.add(second) is False
    assert store.taken() == {"2026-12-07 09:00"}


# ---------- subscription brain ----------

def fake_cli(payload: dict, calls: list):
    def run(cmd, stdin, timeout):
        calls.append((cmd, stdin))
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")
    return run


async def test_subscription_brain_locks_down_cli_and_parses_reply():
    calls = []
    reply = {"answer": "A cleaning is $89.", "intent": "answer", "confident": True}
    brain = SubscriptionBrain(KB, "claude-opus-5-5", "low", runner=fake_cli({"structured_output": reply}, calls))
    out = await brain.reply([("user", "hi"), ("assistant", "Hello!")], "How much is a cleaning?")
    assert out == Reply(**reply)
    cmd, stdin = calls[0]
    assert cmd[1] == "-p"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in cmd and "--no-session-persistence" in cmd
    assert json.loads(cmd[cmd.index("--json-schema") + 1]) == SCHEMA
    assert "Kestrel Dental Studio" in cmd[cmd.index("--system-prompt") + 1]
    assert "Patient: hi" in stdin and "<patient_message>\nHow much is a cleaning?\n</patient_message>" in stdin


async def test_subscription_brain_errors_become_brain_error():
    brain = SubscriptionBrain(KB, "m", "low", runner=fake_cli({"is_error": True, "result": "limit"}, []))
    with pytest.raises(BrainError):
        await brain.reply([], "hi")


# ---------- API brain ----------

class FakeMessages:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def api_brain(response, model="claude-opus-5-5"):
    messages = FakeMessages(response)
    client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return ApiBrain(KB, model, "low", client=client), messages


async def test_api_brain_request_shape_and_reply():
    text = json.dumps({"answer": "Yes, from age 3.", "intent": "answer", "confident": True})
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])
    brain, messages = api_brain(resp)
    out = await brain.reply([], "Do you treat kids?")
    assert out.answer == "Yes, from age 3."
    k = messages.kwargs
    assert k["model"] == "claude-opus-5-5"
    assert k["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert k["fallbacks"] == "default" and k["betas"] == ["server-side-fallback-2026-07-01"]
    assert k["cache_control"] == {"type": "ephemeral"}
    assert k["messages"][-1]["content"].startswith("<patient_message>")


async def test_api_brain_skips_fallbacks_on_models_without_them():
    text = json.dumps({"answer": "ok", "intent": "answer", "confident": True})
    resp = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])
    brain, messages = api_brain(resp, model="claude-haiku-5-5")
    await brain.reply([], "hi")
    assert "fallbacks" not in messages.kwargs and "betas" not in messages.kwargs


async def test_api_brain_refusal_hands_off():
    resp = SimpleNamespace(stop_reason="refusal", content=[])
    brain, _ = api_brain(resp)
    out = await brain.reply([], "something")
    assert out.intent == "human" and out.confident is False
