import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram import Bot

from config import settings
from db.database import get_active_reminders, mark_reminder_fired

logger = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None
_bot: Bot | None = None


def _tz():
    return ZoneInfo(settings.timezone)


async def _fire_reminder(reminder_id: int, text: str):
    if _bot is None:
        return
    try:
        await _bot.send_message(settings.telegram_user_id, f"🔔 *Reminder*\n\n{text}")
        await mark_reminder_fired(reminder_id)
        logger.info("Fired reminder #%d", reminder_id)
    except Exception:
        logger.exception("Failed to fire reminder #%d", reminder_id)


async def start_scheduler(bot: Bot):
    global _scheduler, _bot
    _bot = bot
    _scheduler = AsyncIOScheduler(timezone=_tz())

    reminders = await get_active_reminders()
    now = datetime.now(_tz())
    for r in reminders:
        remind_at = datetime.fromisoformat(r["remind_at"]).replace(tzinfo=_tz())
        if remind_at <= now:
            await _fire_reminder(r["id"], r["text"])
        else:
            _scheduler.add_job(
                _fire_reminder,
                "date",
                run_date=remind_at,
                args=[r["id"], r["text"]],
                id=f"reminder_{r['id']}",
            )

    _scheduler.start()
    logger.info("Scheduler started with %d pending reminders", len(reminders))


async def shutdown_scheduler():
    if _scheduler:
        _scheduler.shutdown(wait=False)


def schedule_reminder(reminder_id: int, text: str, remind_at: datetime):
    if _scheduler is None:
        raise RuntimeError("Scheduler not started")
    _scheduler.add_job(
        _fire_reminder,
        "date",
        run_date=remind_at,
        args=[reminder_id, text],
        id=f"reminder_{reminder_id}",
    )


def cancel_scheduled_reminder(reminder_id: int):
    if _scheduler is None:
        return
    job_id = f"reminder_{reminder_id}"
    try:
        _scheduler.remove_job(job_id)
    except Exception:
        pass


def parse_remind_time(time_str: str) -> datetime:
    now = datetime.now(_tz())

    if time_str.startswith("in "):
        parts = time_str[3:].strip().split()
        if len(parts) >= 2:
            amount = int(parts[0])
            unit = parts[1].lower().rstrip("s")
            if unit == "minute" or unit == "min":
                return now + timedelta(minutes=amount)
            elif unit == "hour":
                return now + timedelta(hours=amount)

    if ":" in time_str:
        time_part = time_str.strip()
        if time_str.lower().startswith("tomorrow"):
            time_part = time_str.split(None, 1)[1] if " " in time_str else "09:00"
            target = now + timedelta(days=1)
        else:
            target = now

        h, m = map(int, time_part.split(":")[:2])
        result = target.replace(hour=h, minute=m, second=0, microsecond=0)
        if result <= now:
            result += timedelta(days=1)
        return result

    raise ValueError(f"Cannot parse time: {time_str}")
