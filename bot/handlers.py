"""Telegram handlers: menu, AI answers, booking flow and human handoff."""

from __future__ import annotations

import logging
import re
from collections import defaultdict, deque
from datetime import date

from aiogram import F, Bot, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandStart, Filter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message,
                           ReplyKeyboardMarkup)

from . import slots
from .brain import HANDOFF, Brain, BrainError
from .config import Config
from .knowledge import Knowledge
from .storage import Booking, BookingStore

log = logging.getLogger(__name__)
router = Router()

BOOK, PRICES, CONTACT, PERSON, CANCEL = "Book a visit", "Prices", "Hours and address", "Talk to a person", "Cancel"
MENU = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text=BOOK), KeyboardButton(text=PRICES)],
              [KeyboardButton(text=CONTACT), KeyboardButton(text=PERSON)]],
    resize_keyboard=True,
    input_field_placeholder="Ask anything about the clinic",
)
BOOK_BUTTON = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=BOOK, callback_data="book")]])
PHONE_RE = re.compile(r"^\+?[\d\s()-]{7,20}$")
USER_TAG = re.compile(r"#u(\d+)")

# Last few turns per patient, so follow-up questions make sense. In memory: fine for a demo.
memory: dict[int, deque[tuple[str, str]]] = defaultdict(lambda: deque(maxlen=8))


class Form(StatesGroup):
    service = State()
    day = State()
    time = State()
    name = State()
    phone = State()
    confirm = State()
    handoff = State()


def _rows(buttons: list[InlineKeyboardButton], width: int) -> list[list[InlineKeyboardButton]]:
    return [buttons[i:i + width] for i in range(0, len(buttons), width)]


async def notify_admin(bot: Bot, cfg: Config, msg: Message, title: str, text: str) -> None:
    user = msg.from_user
    who = user.full_name + (f" (@{user.username})" if user.username else "")
    note = f"{title} #u{user.id}\nFrom: {who}\n\n{text}\n\nReply to this message to answer the patient."
    if cfg.admin_chat_id is None:
        log.info("No ADMIN_CHAT_ID set. Would send:\n%s", note)
        return
    await bot.send_message(cfg.admin_chat_id, note)


# ---------- staff chat: answer a patient by replying to the bot's note ----------

class FromStaffChat(Filter):
    async def __call__(self, msg: Message, cfg: Config) -> bool:
        return cfg.admin_chat_id is not None and msg.chat.id == cfg.admin_chat_id


@router.message(FromStaffChat(), F.reply_to_message, F.text)
async def staff_reply(msg: Message, bot: Bot) -> None:
    tag = USER_TAG.search(msg.reply_to_message.text or "")
    if not tag:
        return
    await bot.send_message(int(tag.group(1)), f"Front desk: {msg.text}")
    await msg.reply("Sent to the patient.")


@router.message(FromStaffChat())
async def staff_chatter(msg: Message) -> None:
    """Staff talking among themselves: the bot stays quiet."""


# ---------- menu ----------

@router.message(CommandStart())
async def start(msg: Message, state: FSMContext, kb: Knowledge) -> None:
    await state.clear()
    await msg.answer(
        f"Hi {msg.from_user.first_name}! I'm the assistant of {kb.name}.\n\n"
        "Ask me anything about prices, visits or insurance, or book a visit in a few taps.\n\n"
        "Demo bot by Mirzoyoqub R. This is not a real clinic.",
        reply_markup=MENU,
    )


@router.message(Command("cancel"))
@router.message(F.text == CANCEL)
async def cancel(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await msg.answer("Okay, cancelled. Anything else I can help with?", reply_markup=MENU)


@router.message(F.text == PRICES)
async def prices(msg: Message, state: FSMContext, kb: Knowledge) -> None:
    await state.clear()
    await msg.answer(kb.price_list, reply_markup=BOOK_BUTTON)


@router.message(F.text == CONTACT)
async def contact(msg: Message, state: FSMContext, kb: Knowledge) -> None:
    await state.clear()
    await msg.answer(kb.contact_card)


@router.message(F.text == PERSON)
async def person(msg: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Form.handoff)
    await msg.answer("Sure. Write your message, and someone from the front desk will reply right here.",
                     reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=CANCEL)]], resize_keyboard=True))


@router.message(Form.handoff, F.text)
async def handoff(msg: Message, state: FSMContext, bot: Bot, cfg: Config) -> None:
    await state.clear()
    await notify_admin(bot, cfg, msg, "Message for the front desk", msg.text)
    await msg.answer("Sent. The front desk usually replies within 15 minutes during opening hours.",
                     reply_markup=MENU)


# ---------- booking ----------

@router.message(F.text == BOOK)
async def book_from_menu(msg: Message, state: FSMContext, kb: Knowledge) -> None:
    await ask_service(msg, state, kb)


@router.callback_query(F.data == "book")
async def book_from_button(cb: CallbackQuery, state: FSMContext, kb: Knowledge) -> None:
    await cb.answer()
    await ask_service(cb.message, state, kb)


async def ask_service(msg: Message, state: FSMContext, kb: Knowledge) -> None:
    await state.clear()
    await state.set_state(Form.service)
    buttons = [InlineKeyboardButton(text=f"{s.name}, {s.price}", callback_data=f"svc:{i}")
               for i, s in enumerate(kb.services)]
    await msg.answer("What would you like to book?",
                     reply_markup=InlineKeyboardMarkup(inline_keyboard=_rows(buttons, 1)))


@router.callback_query(Form.service, F.data.startswith("svc:"))
async def pick_service(cb: CallbackQuery, state: FSMContext, kb: Knowledge) -> None:
    service = kb.services[int(cb.data.split(":")[1])]
    await state.update_data(service=service.name)
    await show_days(cb.message, state, f"{service.name}. Which day suits you?")
    await cb.answer()


async def show_days(msg: Message, state: FSMContext, text: str) -> None:
    await state.set_state(Form.day)
    days = slots.open_days(date.today())
    buttons = [InlineKeyboardButton(text=slots.day_label(d), callback_data=f"day:{d.isoformat()}") for d in days]
    await msg.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=_rows(buttons, 3)))


@router.callback_query(Form.day, F.data.startswith("day:"))
async def pick_day(cb: CallbackQuery, state: FSMContext, store: BookingStore) -> None:
    day = date.fromisoformat(cb.data.split(":", 1)[1])
    times = slots.free_times(day, store.taken())
    if not times:
        await cb.answer("That day is full. Please pick another one.", show_alert=True)
        return
    await state.update_data(day=day.isoformat())
    await state.set_state(Form.time)
    buttons = [InlineKeyboardButton(text=t, callback_data=f"time:{t}") for t in times]
    await cb.message.edit_text(f"{slots.day_label(day)}. These times are free:",
                               reply_markup=InlineKeyboardMarkup(inline_keyboard=_rows(buttons, 4)))
    await cb.answer()


@router.callback_query(Form.time, F.data.startswith("time:"))
async def pick_time(cb: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(time=cb.data.split(":", 1)[1])
    await state.set_state(Form.name)
    await cb.message.edit_text("Great. What's your full name?")
    await cb.answer()


@router.message(Form.name, F.text)
async def get_name(msg: Message, state: FSMContext) -> None:
    name = msg.text.strip()
    if len(name) < 2 or len(name) > 80:
        await msg.answer("Please send your full name.")
        return
    await state.update_data(name=name)
    await state.set_state(Form.phone)
    share = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Share my phone number", request_contact=True)],
                                          [KeyboardButton(text=CANCEL)]], resize_keyboard=True)
    await msg.answer("Thanks! Tap the button to share your phone number, or type it.", reply_markup=share)


@router.message(Form.phone)
async def get_phone(msg: Message, state: FSMContext) -> None:
    phone = msg.contact.phone_number if msg.contact else (msg.text or "").strip()
    if not PHONE_RE.match(phone):
        await msg.answer("That doesn't look like a phone number. Please try again.")
        return
    await state.update_data(phone=phone)
    await state.set_state(Form.confirm)
    d = await state.get_data()
    day = slots.day_label(date.fromisoformat(d["day"]))
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Confirm", callback_data="ok"),
        InlineKeyboardButton(text="Change", callback_data="book"),
    ]])
    await msg.answer("Got it.", reply_markup=MENU)
    await msg.answer(f"Please check your booking:\n\n{d['service']}\n{day} at {d['time']}\n{d['name']}, {phone}",
                     reply_markup=keyboard)


@router.callback_query(Form.confirm, F.data == "ok")
async def confirm(cb: CallbackQuery, state: FSMContext, store: BookingStore, bot: Bot, cfg: Config) -> None:
    d = await state.get_data()
    booking = Booking(user_id=cb.from_user.id, name=d["name"], phone=d["phone"],
                      service=d["service"], day=d["day"], time=d["time"])
    if not store.add(booking):
        await cb.answer("Sorry, someone just took that time.", show_alert=True)
        await show_days(cb.message, state, "That time was just taken. Please pick a day again.")
        return
    await state.clear()
    day = slots.day_label(date.fromisoformat(booking.day))
    await cb.message.edit_text(
        f"You're booked: {booking.service}, {day} at {booking.time}.\n\n"
        "Please arrive 10 minutes early and bring your ID and insurance card. "
        "To change or cancel, just write here.\n\n(Demo: no real appointment was made.)")
    await cb.answer("Booked!")
    if cfg.admin_chat_id is not None:
        await bot.send_message(cfg.admin_chat_id,
                               f"New booking #u{booking.user_id}\n{booking.service}\n{day} at {booking.time}\n"
                               f"{booking.name}, {booking.phone}")


# ---------- everything else: the AI answers ----------

@router.message(StateFilter(None), F.text)
async def ai_answer(msg: Message, bot: Bot, brain: Brain, cfg: Config) -> None:
    await bot.send_chat_action(msg.chat.id, ChatAction.TYPING)
    history = memory[msg.from_user.id]
    try:
        reply = await brain.reply(list(history), msg.text)
    except BrainError as e:
        log.warning("AI unavailable (%s), handing off", e)
        await notify_admin(bot, cfg, msg, "Question the bot couldn't answer", msg.text)
        await msg.answer(HANDOFF)
        return

    history.append(("user", msg.text))
    history.append(("assistant", reply.answer))
    markup = BOOK_BUTTON if reply.intent in ("book", "emergency") else None
    await msg.answer(reply.answer, reply_markup=markup)
    if reply.intent == "human" or not reply.confident:
        await notify_admin(bot, cfg, msg, "Patient needs the front desk", msg.text)
