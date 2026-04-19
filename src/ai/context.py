from datetime import datetime

from db.database import get_recent_messages
from vault.manager import get_today_note, get_recent_journals, search_notes


SYSTEM_BASE = """You are a personal AI assistant communicating via Telegram. \
You help with day planning, journaling, notes, and general questions. \
Be concise and practical. Use markdown formatting when helpful. \
Respond in the same language the user writes in."""


async def build_system_prompt(user_message: str = "") -> str:
    parts = [SYSTEM_BASE]

    now = datetime.now()
    parts.append(f"\nCurrent date and time: {now.strftime('%A, %B %d, %Y %H:%M')}")

    today_plan = get_today_note("daily")
    if today_plan:
        plan_text = str(today_plan)[:1000]
        parts.append(f"\n--- Today's plan ---\n{plan_text}")

    journals = get_recent_journals(count=2)
    if journals:
        for j in journals:
            date = j.metadata.get("date", "")
            text = str(j)[:500]
            parts.append(f"\n--- Journal ({date}) ---\n{text}")

    if user_message:
        relevant = search_notes(user_message, limit=3)
        if relevant:
            parts.append("\n--- Relevant notes ---")
            for note in relevant:
                parts.append(f"[{note['date']}] {note['title']}: {note['snippet'][:200]}")

    return "\n".join(parts)


async def get_history() -> list[dict]:
    return await get_recent_messages()
