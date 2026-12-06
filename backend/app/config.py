"""Runtime configuration. Secrets come only from the environment or .env and
are never logged, returned or written anywhere."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
load_dotenv(ROOT / ".env", override=False)

# Fictional "now" used for every date calculation in the prototype.
REFERENCE_TIME = datetime.fromisoformat("2026-12-07T08:00:00+05:30")


@dataclass(frozen=True)
class GroqSettings:
    api_key: str | None
    model: str
    temperature: float
    reasoning_effort: str
    timeout_s: float
    max_completion_tokens: int

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def __repr__(self) -> str:  # never show the key
        return f"GroqSettings(model={self.model!r}, configured={self.configured})"


def groq_settings() -> GroqSettings:
    return GroqSettings(
        api_key=os.getenv("GROQ_API_KEY") or None,
        model=os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b",
        temperature=float(os.getenv("GROQ_TEMPERATURE") or 0.2),
        reasoning_effort=os.getenv("GROQ_REASONING_EFFORT") or "low",
        timeout_s=float(os.getenv("GROQ_TIMEOUT_S") or 30),
        max_completion_tokens=int(os.getenv("GROQ_MAX_COMPLETION_TOKENS") or 2000),
    )
