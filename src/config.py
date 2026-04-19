from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    telegram_bot_token: str
    telegram_user_id: int

    # Where to run Claude Code: "local" (subprocess on this host)
    # or "ssh" (connect to a remote box).
    claude_mode: str = "ssh"
    claude_binary: str = "claude"

    # Only required when claude_mode == "ssh"
    ssh_host: str = ""
    ssh_port: int = 22
    ssh_user: str = ""
    ssh_password: str = ""

    vault_path: Path = Path("./vault")
    db_path: Path = Path("./data/bot.db")
    timezone: str = "Europe/Moscow"

    max_context_messages: int = 20
    claude_timeout_seconds: int = 180


settings = Settings()
