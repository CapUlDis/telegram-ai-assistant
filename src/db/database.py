import aiosqlite

from config import settings

_db: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    global _db
    if _db is None:
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        _db = await aiosqlite.connect(settings.db_path)
        _db.row_factory = aiosqlite.Row
    return _db


async def init_db():
    db = await get_db()
    await db.executescript("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            remind_at TIMESTAMP NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            fired INTEGER DEFAULT 0
        );
    """)
    await db.commit()


async def add_message(role: str, content: str):
    db = await get_db()
    await db.execute(
        "INSERT INTO chat_history (role, content) VALUES (?, ?)",
        (role, content),
    )
    await db.commit()


async def get_recent_messages(limit: int = 20) -> list[dict]:
    db = await get_db()
    cursor = await db.execute(
        "SELECT role, content FROM chat_history ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    rows = await cursor.fetchall()
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


async def add_reminder(text: str, remind_at: str) -> int:
    db = await get_db()
    cursor = await db.execute(
        "INSERT INTO reminders (text, remind_at) VALUES (?, ?)",
        (text, remind_at),
    )
    await db.commit()
    return cursor.lastrowid


async def get_active_reminders() -> list[dict]:
    db = await get_db()
    cursor = await db.execute(
        "SELECT id, text, remind_at FROM reminders WHERE fired = 0 ORDER BY remind_at",
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def mark_reminder_fired(reminder_id: int):
    db = await get_db()
    await db.execute("UPDATE reminders SET fired = 1 WHERE id = ?", (reminder_id,))
    await db.commit()


async def delete_reminder(reminder_id: int) -> bool:
    db = await get_db()
    cursor = await db.execute(
        "DELETE FROM reminders WHERE id = ? AND fired = 0", (reminder_id,)
    )
    await db.commit()
    return cursor.rowcount > 0
