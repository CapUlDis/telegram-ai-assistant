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


def _build_cmd_args(system_prompt: str) -> list[str]:
    args = [settings.claude_binary, "-p", "--dangerously-skip-permissions"]
    if system_prompt:
        args.extend(["--append-system-prompt", system_prompt])
    return args


async def _chat_local(full_prompt: str, system_prompt: str) -> str:
    args = _build_cmd_args(system_prompt)
    logger.info("Running local claude (prompt len=%d)", len(full_prompt))
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input=full_prompt.encode()),
            timeout=settings.claude_timeout_seconds,
        )
        if proc.returncode != 0:
            err = (stderr or b"").decode(errors="replace").strip()
            logger.error("claude exited with %s: %s", proc.returncode, err)
            return f"_Claude error (exit {proc.returncode})_\n\n{err[:500]}"
        return (stdout or b"").decode(errors="replace").strip() or "_Empty response from Claude_"
    except asyncio.TimeoutError:
        logger.exception("Timeout waiting for local claude")
        return "_Timed out waiting for Claude. Try again._"
    except FileNotFoundError:
        logger.exception("claude binary not found")
        return "_Claude binary not found. Check `claude_binary` setting._"


async def _chat_ssh(full_prompt: str, system_prompt: str) -> str:
    args = _build_cmd_args(system_prompt)
    # Shell-quote for remote execution; stdin carries the prompt.
    cmd = " ".join(shlex.quote(a) for a in args)
    logger.info("Running remote claude via SSH (prompt len=%d)", len(full_prompt))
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


async def chat(
    system_prompt: str,
    user_message: str,
    history: list[dict] | None = None,
    max_tokens: int | None = None,
) -> str:
    """Send a prompt to Claude Code either locally or via SSH, depending on config."""
    full_prompt = _format_history(history) + user_message
    if settings.claude_mode == "local":
        return await _chat_local(full_prompt, system_prompt)
    return await _chat_ssh(full_prompt, system_prompt)
