import os
from datetime import datetime
from pathlib import Path

import frontmatter

from config import settings


def _vault_root() -> Path:
    path = settings.vault_path.resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ensure_folders():
    root = _vault_root()
    for folder in ("daily", "journal", "inbox", "projects"):
        (root / folder).mkdir(exist_ok=True)


_ensure_folders()


def save_note(
    folder: str,
    content: str,
    title: str | None = None,
    note_type: str = "note",
    tags: list[str] | None = None,
    filename: str | None = None,
) -> Path:
    root = _vault_root()
    (root / folder).mkdir(parents=True, exist_ok=True)

    now = datetime.now()
    if filename is None:
        filename = f"{now.strftime('%Y-%m-%d')}.md"

    metadata = {
        "date": now.strftime("%Y-%m-%d"),
        "type": note_type,
    }
    if tags:
        metadata["tags"] = tags

    header = title or f"{note_type.capitalize()} — {now.strftime('%B %d, %Y')}"
    post = frontmatter.Post(f"# {header}\n\n{content}", **metadata)

    filepath = root / folder / filename
    filepath.write_text(frontmatter.dumps(post), encoding="utf-8")
    return filepath


def append_to_note(filepath: Path, section: str, content: str):
    text = filepath.read_text(encoding="utf-8")
    text += f"\n\n## {section}\n\n{content}"
    filepath.write_text(text, encoding="utf-8")


def read_note(filepath: Path) -> frontmatter.Post | None:
    if not filepath.exists():
        return None
    return frontmatter.load(str(filepath))


def get_today_note(folder: str) -> frontmatter.Post | None:
    today = datetime.now().strftime("%Y-%m-%d")
    filepath = _vault_root() / folder / f"{today}.md"
    return read_note(filepath)


def list_notes(folder: str, limit: int = 10) -> list[Path]:
    folder_path = _vault_root() / folder
    if not folder_path.exists():
        return []
    files = sorted(folder_path.glob("*.md"), key=os.path.getmtime, reverse=True)
    return files[:limit]


def search_notes(query: str, limit: int = 10) -> list[dict]:
    results = []
    query_lower = query.lower()
    for md_file in _vault_root().rglob("*.md"):
        try:
            text = md_file.read_text(encoding="utf-8")
        except Exception:
            continue
        if query_lower in text.lower():
            post = frontmatter.loads(text)
            results.append({
                "path": md_file,
                "title": md_file.stem,
                "type": post.metadata.get("type", "unknown"),
                "date": post.metadata.get("date", ""),
                "snippet": _extract_snippet(text, query_lower),
            })
            if len(results) >= limit:
                break
    return results


def _extract_snippet(text: str, query: str, context_chars: int = 100) -> str:
    idx = text.lower().find(query)
    if idx == -1:
        return text[:200]
    start = max(0, idx - context_chars)
    end = min(len(text), idx + len(query) + context_chars)
    snippet = text[start:end].replace("\n", " ")
    if start > 0:
        snippet = "..." + snippet
    if end < len(text):
        snippet += "..."
    return snippet


def get_recent_journals(count: int = 3) -> list[frontmatter.Post]:
    files = list_notes("journal", limit=count)
    notes = []
    for f in files:
        post = read_note(f)
        if post:
            notes.append(post)
    return notes
