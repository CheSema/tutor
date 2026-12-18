"""Read deployment settings only when their corresponding feature is enabled."""

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MODELS = {"openai": "gpt-4.1-mini", "openrouter": "openai/gpt-4.1-mini"}


def owner_id(name):
    value = os.getenv(name, "")
    if not value.isascii() or not value.isdecimal() or len(value) > 15 or int(value) == 0:
        raise ValueError(f"{name} must be a positive Telegram user ID.")
    return int(value)


def deck_settings():
    path = os.getenv("DUTCH_DECK_DB")
    if not path:
        raise ValueError("DUTCH_DECK_DB is required.")
    return Path(path), owner_id("DUTCH_DECK_OWNER")


@dataclass(frozen=True)
class TelegramSettings:
    owner: int
    token: str = field(repr=False)

    @classmethod
    def load(cls):
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise ValueError("--telegram requires TELEGRAM_BOT_TOKEN.")
        return cls(owner_id("PILOT_TELEGRAM_USER_ID"), token)


@dataclass(frozen=True)
class AISettings:
    key: str = field(repr=False)
    provider: str
    model: str
    usage_path: Path
    codex_bin: str
    codex_home: Path
    codex_model: str

    @classmethod
    def load(cls, db: Path, *, required=False):
        key = os.getenv("PILOT_OPENAI_API_KEY", "").strip()
        if not key:
            if required:
                raise ValueError("PILOT_OPENAI_API_KEY is missing.")
            return None
        provider = os.getenv("PILOT_AI_PROVIDER", "openai")
        if provider not in DEFAULT_MODELS:
            raise ValueError("PILOT_AI_PROVIDER must be openai or openrouter.")
        if key.startswith("sk-or-") != (provider == "openrouter"):
            raise ValueError("The configured AI key belongs to a different provider.")
        return cls(
            key, provider, os.getenv("PILOT_OPENAI_MODEL") or DEFAULT_MODELS[provider],
            db.with_name("ai-usage.sqlite3"), os.getenv("PILOT_CODEX_BIN", ""),
            Path(os.getenv("PILOT_CODEX_HOME") or db.parent / "codex"),
            os.getenv("PILOT_CODEX_MODEL") or "gpt-6.2-sol",
        )


def external_notices():
    """Only one process should consume the two notification queues."""
    mode = os.getenv("TUTOR_NOTICE_MODE", "telegram")
    if mode not in {"telegram", "external"}:
        raise ValueError("TUTOR_NOTICE_MODE must be telegram or external.")
    return mode == "external"


def state_directory():
    path = os.getenv("TUTOR_STATE_DIR") or os.getenv("STATE_DIRECTORY")
    if not path or not Path(path).is_absolute() or ":" in path:
        raise ValueError("Provide one absolute TUTOR_STATE_DIR.")
    return Path(path)
