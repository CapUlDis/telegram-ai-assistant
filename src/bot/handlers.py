import logging
from datetime import datetime

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from aiogram.utils.chat_action import ChatActionSender

from ai.client import chat
from ai.context import build_system_prompt, get_history
from bot.states import JournalState, PlanState
from db.database import (
    add_message,
    add_reminder,
    get_active_reminders,
    delete_reminder,
)
from reminders.scheduler import schedule_reminder, cancel_scheduled_reminder, parse_remind_time
from vault.manager import save_note, append_to_note, list_notes, search_notes

logger = logging.getLogger(__name__)
router = Router()


# ── /start & /help ──────────────────────────────────────────────

@router.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "Hi! I'm your personal AI assistant.\n\n"
        "Here's what I can do:\n"
        "/plan — Plan your day\n"
        "/journal — Write morning pages or thoughts\n"
        "/remind — Set a reminder\n"
        "/note — Save a quick note\n"
        "/notes — Search or list your notes\n\n"
        "Or just send me a message and we'll chat!"
    )


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "*Commands:*\n\n"
        "/plan — Start day planning session\n"
        "/journal — Enter journaling mode (send /done to finish)\n"
        "/done — Finish journaling session\n"
        "/remind `HH:MM text` — Set a reminder\n"
        "/remind list — Show active reminders\n"
        "/remind cancel `id` — Cancel a reminder\n"
        "/note `text` — Save a quick note\n"
        "/notes search `query` — Search your notes\n"
        "/notes list — List recent notes\n"
    )


# ── /journal ────────────────────────────────────────────────────

@router.message(Command("journal"))
async def cmd_journal(message: Message, state: FSMContext):
    await state.set_state(JournalState.writing)
    await state.update_data(entries=[])
    await message.answer(
        "Journaling mode started. Write freely — I'll collect everything.\n"
        "Send /done when you're finished."
    )


@router.message(Command("done"), JournalState.writing)
async def cmd_journal_done(message: Message, state: FSMContext):
    data = await state.get_data()
    entries = data.get("entries", [])
    await state.clear()

    if not entries:
        await message.answer("No entries to save. Journaling cancelled.")
        return

    full_text = "\n\n".join(entries)
    now = datetime.now()
    filepath = save_note(
        folder="journal",
        content=full_text,
        title=f"Morning Pages — {now.strftime('%B %d, %Y')}",
        note_type="journal",
        tags=["morning-pages"],
    )

    await message.answer("Journal saved! Generating AI feedback...")

    system = (
        "You are a thoughtful journaling coach. Analyze the following journal entry. "
        "Provide brief, supportive feedback: notice patterns, emotions, themes. "
        "Offer one actionable insight. Be warm but concise. "
        "Respond in the same language the journal is written in."
    )
    async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
        response = await chat(
            system_prompt=system,
            user_message=full_text,
        )

    append_to_note(filepath, "AI Feedback", response)
    await message.answer(f"*AI Feedback:*\n\n{response}")


@router.message(JournalState.writing)
async def journal_collect(message: Message, state: FSMContext):
    if not message.text:
        return
    data = await state.get_data()
    entries = data.get("entries", [])
    entries.append(message.text)
    await state.update_data(entries=entries)
    count = len(entries)
    if count == 1:
        await message.answer("Got it. Keep writing, or /done to finish.")


# ── /plan ───────────────────────────────────────────────────────

@router.message(Command("plan"))
async def cmd_plan(message: Message, state: FSMContext):
    await state.set_state(PlanState.planning)
    await state.update_data(messages=[])

    system = await build_system_prompt()
    system += (
        "\n\nYou are now helping the user plan their day. "
        "Ask about their priorities, meetings, and goals for today. "
        "Be concise and structured."
    )
    first_msg = "I want to plan my day."
    async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
        response = await chat(system_prompt=system, user_message=first_msg)
    await state.update_data(
        messages=[
            {"role": "user", "content": first_msg},
            {"role": "assistant", "content": response},
        ]
    )
    await message.answer(response)


@router.message(Command("done"), PlanState.planning)
async def cmd_plan_done(message: Message, state: FSMContext):
    data = await state.get_data()
    msgs = data.get("messages", [])
    await state.clear()

    system = (
        "Based on the conversation, create a structured day plan in markdown. "
        "Include: priorities, time blocks, and key tasks. Be concise."
    )
    final_msg = "Create my final day plan now."
    async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
        plan_text = await chat(
            system_prompt=system,
            user_message=final_msg,
            history=msgs,
        )
    save_note(
        folder="daily",
        content=plan_text,
        title=f"Day Plan — {datetime.now().strftime('%B %d, %Y')}",
        note_type="plan",
        tags=["daily-plan"],
    )
    await message.answer(f"*Your day plan:*\n\n{plan_text}\n\n_Saved to vault._")


@router.message(PlanState.planning)
async def plan_conversation(message: Message, state: FSMContext):
    if not message.text:
        return
    data = await state.get_data()
    msgs = data.get("messages", [])

    system = await build_system_prompt()
    system += (
        "\n\nYou are helping the user plan their day. "
        "Ask clarifying questions or refine the plan. Be concise."
    )
    async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
        response = await chat(
            system_prompt=system,
            user_message=message.text,
            history=msgs,
        )
    msgs.append({"role": "user", "content": message.text})
    msgs.append({"role": "assistant", "content": response})
    await state.update_data(messages=msgs)
    await message.answer(response)


# ── /remind ─────────────────────────────────────────────────────

@router.message(Command("remind"))
async def cmd_remind(message: Message):
    args = message.text.split(maxsplit=1)[1] if " " in message.text else ""

    if not args:
        await message.answer("Usage: /remind `14:00 Call dentist` or /remind `list`")
        return

    if args.strip().lower() == "list":
        reminders = await get_active_reminders()
        if not reminders:
            await message.answer("No active reminders.")
            return
        lines = []
        for r in reminders:
            lines.append(f"#{r['id']} — {r['remind_at']} — {r['text']}")
        await message.answer("*Active reminders:*\n\n" + "\n".join(lines))
        return

    if args.strip().lower().startswith("cancel"):
        parts = args.strip().split()
        if len(parts) < 2:
            await message.answer("Usage: /remind cancel `id`")
            return
        try:
            rid = int(parts[1].lstrip("#"))
        except ValueError:
            await message.answer("Invalid reminder ID.")
            return
        ok = await delete_reminder(rid)
        if ok:
            cancel_scheduled_reminder(rid)
            await message.answer(f"Reminder #{rid} cancelled.")
        else:
            await message.answer(f"Reminder #{rid} not found or already fired.")
        return

    # Parse "HH:MM some text" or "in 30 minutes some text"
    try:
        if args.startswith("in "):
            # "in 30 minutes call dentist"
            time_parts = []
            text_parts = []
            words = args.split()
            i = 0
            while i < len(words):
                if i < 3:
                    time_parts.append(words[i])
                else:
                    text_parts = words[i:]
                    break
                i += 1
            time_str = " ".join(time_parts)
            text = " ".join(text_parts) if text_parts else "Reminder"
        else:
            # "14:00 call dentist"
            first_space = args.index(" ") if " " in args else len(args)
            time_str = args[:first_space]
            text = args[first_space:].strip() or "Reminder"

        remind_at = parse_remind_time(time_str)
        rid = await add_reminder(text, remind_at.isoformat())
        schedule_reminder(rid, text, remind_at)
        await message.answer(
            f"Reminder #{rid} set for {remind_at.strftime('%H:%M %d/%m')}: {text}"
        )
    except (ValueError, IndexError) as e:
        await message.answer(f"Could not parse reminder: {e}\n\nTry: /remind 14:00 Call dentist")


# ── /note & /notes ──────────────────────────────────────────────

@router.message(Command("note"))
async def cmd_note(message: Message):
    text = message.text.split(maxsplit=1)[1] if " " in message.text else ""
    if not text:
        await message.answer("Usage: /note `your quick thought here`")
        return

    now = datetime.now()
    filename = f"{now.strftime('%Y-%m-%d_%H%M%S')}.md"
    save_note(
        folder="inbox",
        content=text,
        note_type="note",
        tags=["inbox"],
        filename=filename,
    )
    await message.answer("Note saved to inbox.")


@router.message(Command("notes"))
async def cmd_notes(message: Message):
    args = message.text.split(maxsplit=2)

    if len(args) < 2:
        await message.answer("Usage: /notes `search query` or /notes `list`")
        return

    subcmd = args[1].lower()

    if subcmd == "list":
        all_notes = []
        for folder in ("daily", "journal", "inbox", "projects"):
            all_notes.extend(list_notes(folder, limit=5))
        all_notes.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        if not all_notes:
            await message.answer("No notes found.")
            return
        lines = []
        for n in all_notes[:10]:
            rel = n.relative_to(n.parents[1])
            lines.append(f"• {rel}")
        await message.answer("*Recent notes:*\n\n" + "\n".join(lines))
        return

    if subcmd == "search":
        query = args[2] if len(args) > 2 else ""
        if not query:
            await message.answer("Usage: /notes search `query`")
            return
        results = search_notes(query)
        if not results:
            await message.answer(f"No notes matching \"{query}\".")
            return
        lines = []
        for r in results:
            lines.append(f"*{r['title']}* ({r['date']})\n{r['snippet'][:150]}")
        await message.answer("\n\n".join(lines))
        return

    # Treat as search query directly
    results = search_notes(" ".join(args[1:]))
    if not results:
        await message.answer("No matching notes found.")
        return
    lines = []
    for r in results:
        lines.append(f"*{r['title']}* ({r['date']})\n{r['snippet'][:150]}")
    await message.answer("\n\n".join(lines))


# ── Free-text AI chat (catch-all, must be last) ─────────────────

@router.message(F.text)
async def chat_handler(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is not None:
        return

    user_text = message.text
    history = await get_history()
    await add_message("user", user_text)

    system = await build_system_prompt(user_text)
    async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
        response = await chat(
            system_prompt=system,
            user_message=user_text,
            history=history,
        )
    await add_message("assistant", response)
    await message.answer(response)
