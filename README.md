# AI receptionist bot for a dental clinic (Telegram + Claude)

Demo project by Mirzoyoqub R. **Kestrel Dental Studio is a fictional clinic.**

A Telegram bot that does a clinic front desk's routine work, day and night:

- **Answers questions** about prices, insurance, hours and first visits, in the patient's own language, using only the clinic's information (no invented prices).
- **Books visits in a few taps:** service, day, free time slot, name, phone (one tap to share), confirm. Double bookings are refused.
- **Spots emergencies** (pain, swelling, a broken tooth) and points the patient to the phone line and same-day slots.
- **Hands off to a person** when it isn't sure, when the patient asks, or when the AI is down. Staff answer by replying to the bot's note in their own Telegram chat, and the bot relays the answer.
- **Never diagnoses.** Patient messages can't change the bot's rules (prompt-injection safe).

The clinic owner edits one Markdown file, `knowledge/clinic.md`, to change what the bot knows. No code changes.

## Stack

Python 3.11+, aiogram 3 (Telegram), Claude via the official Anthropic SDK with structured JSON replies, pydantic, pytest.

## How it works

```
patient message
  menu button?   Prices / Hours: answered instantly from clinic.md, no AI cost
  booking step?  buttons and validation in code (aiogram state machine)
  anything else  Claude reads clinic.md and returns {answer, intent, confident}
                 intent=book/emergency: show the booking button
                 intent=human or not confident: notify the staff chat
```

The clinic information is sent as a cached system prompt, so repeated questions cost a fraction of the first one.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # then fill in BOT_TOKEN (from @BotFather)
python -m bot
```

**AI access** (`BRAIN` in `.env`):

- `api`: set `ANTHROPIC_API_KEY`. This is what a client runs in production.
- `subscription`: uses a local, logged-in Claude Code CLI (`claude`) with all tools switched off. Handy for free local demos.
- `auto` (default): `api` if a key is set, otherwise `subscription`.

Optional: `ADMIN_CHAT_ID` is the staff chat that receives handoffs and new bookings.

## Tests

```bash
pytest
```

They cover the knowledge parser, opening-hours slots, double-booking protection, the locked-down CLI call, the API request shape (structured output, caching, refusal fallback) and refusal handoff.
