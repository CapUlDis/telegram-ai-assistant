import asyncio
import logging
import shlex

import asyncssh

from config import settings

logger = logging.getLogger(__name__)


def _format_history(history: list[dict] | None) -> str:
    if not history:
        return ""
    lines = ["## Previous conversation", ""]
    for msg in history:
        role = "User" if msg["role"] == "user" else "Assistant"
        lines.append(f"**{role}:** {msg['content']}")
        lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


async def chat(
    system_prompt: str,
    user_message: str,
    history: list[dict] | None = None,
    max_tokens: int | None = None,
) -> str:
    """Send a prompt to Claude Code running on the remote SSH server.

    The full prompt is piped to `claude -p` via stdin.
    The system prompt is attached via `--append-system-prompt`.
    """
    full_prompt = _format_history(history) + user_message

    cmd_parts = ["claude", "-p", "--dangerously-skip-permissions"]
    if system_prompt:
        cmd_parts.extend(["--append-system-prompt", shlex.quote(system_prompt)])
    cmd = " ".join(cmd_parts)

    logger.info("Running remote claude (prompt len=%d)", len(full_prompt))

    try:
        async with asyncssh.connect(
            host=settings.ssh_host,
            port=settings.ssh_port,
            username=settings.ssh_user,
            password=settings.ssh_password,
            known_hosts=None,
        ) as conn:
            result = await asyncio.wait_for(
                conn.run(cmd, input=full_prompt, check=False),
                timeout=settings.claude_timeout_seconds,
            )
            if result.exit_status != 0:
                logger.error("claude exited with %s: %s", result.exit_status, result.stderr)
                return f"_Claude error (exit {result.exit_status})_\n\n{(result.stderr or '').strip()[:500]}"
            return (result.stdout or "").strip() or "_Empty response from Claude_"
    except asyncio.TimeoutError:
        logger.exception("Timeout waiting for remote claude")
        return "_Timed out waiting for Claude. Try again._"
    except (asyncssh.Error, OSError):
        logger.exception("SSH error")
        return "_SSH connection error. Check server availability._"
