"""Configurable, model-aware Gemini Developer API factory with Free Tier failover support.

All credentials stay strictly inside the backend environment.
Never exposes GEMINI_API_KEY in logs, errors, or API responses.
"""

from __future__ import annotations

from typing import Any

from google.genai import types
from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import Settings, get_settings


class GeminiNotConfiguredError(RuntimeError):
    """Raised when Gemini is disabled or GEMINI_API_KEY / model ID is missing."""


# Official Google documentation thinking-level compatibility per Free Tier model:
# - gemini-helium:         MINIMAL, LOW, MEDIUM, HIGH, XHIGH
# - gemini-3.8-flash:      LOW, MEDIUM, HIGH  (MINIMAL is unsupported and errors!)
# - gemini-3.5-flash-lite: MINIMAL, LOW, MEDIUM, HIGH
# - gemini-4-hydrogen:     LOW, MEDIUM, HIGH, XHIGH  (MINIMAL is unsupported!)
MODEL_THINKING_PROFILES: dict[str, dict[str, Any]] = {
    "gemini-helium": {
        "supported": ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"),
        "default": "LOW",
    },
    "gemini-3.8-flash": {
        "supported": ("LOW", "MEDIUM", "HIGH"),
        "default": "LOW",
    },
    "gemini-3.5-flash-lite": {
        "supported": ("MINIMAL", "LOW", "MEDIUM", "HIGH"),
        "default": "MINIMAL",
    },
    "gemini-4-hydrogen": {
        "supported": ("LOW", "MEDIUM", "HIGH", "XHIGH"),
        "default": "LOW",
    },
}

_THINKING_ENUM_MAP: dict[str, types.ThinkingLevel] = {
    "MINIMAL": types.ThinkingLevel.MINIMAL,
    "LOW": types.ThinkingLevel.LOW,
    "MEDIUM": types.ThinkingLevel.MEDIUM,
    "HIGH": types.ThinkingLevel.HIGH,
    "XHIGH": types.ThinkingLevel.XHIGH,
}


def _parse_model_thinking_overrides(raw: str) -> dict[str, str]:
    """Parse optional CSV overrides like 'gemini-helium:MINIMAL,gemini-3.8-flash:LOW'."""
    overrides: dict[str, str] = {}
    if not raw or not raw.strip():
        return overrides
    for entry in raw.split(","):
        if ":" not in entry:
            continue
        model_key, level_val = entry.split(":", 1)
        m = model_key.strip().lower()
        lv = level_val.strip().upper()
        if m and lv in _THINKING_ENUM_MAP:
            overrides[m] = lv
    return overrides


def resolve_thinking_level_for_model(
    model_id: str,
    settings: Settings | None = None,
) -> types.ThinkingLevel | None:
    """Return a model-safe ThinkingLevel, avoiding unsupported settings per model."""
    cfg = settings or get_settings()
    key = model_id.strip().lower()
    profile = MODEL_THINKING_PROFILES.get(key)
    overrides = _parse_model_thinking_overrides(cfg.gemini_model_thinking_levels)

    # Priority: per-model override -> explicit global GEMINI_THINKING_LEVEL -> model default
    candidate = overrides.get(key) or (cfg.gemini_thinking_level.strip().upper() if cfg.gemini_thinking_level else "")
    if not candidate and profile:
        candidate = str(profile["default"])
    if not candidate:
        return None

    if candidate not in _THINKING_ENUM_MAP:
        candidate = str(profile["default"]) if profile else "LOW"

    if profile:
        supported = tuple(profile["supported"])
        if candidate not in supported:
            # Clamp unsupported level (e.g., MINIMAL requested for gemini-3.8-flash / gemini-4-hydrogen)
            if candidate == "MINIMAL" and "LOW" in supported:
                candidate = "LOW"
            else:
                candidate = str(profile["default"])

    return _THINKING_ENUM_MAP.get(candidate)


def get_configured_model_chain(settings: Settings | None = None) -> list[str]:
    cfg = settings or get_settings()
    return cfg.gemini_model_chain


def get_gemini_chat_model(
    model_id: str | None = None,
    temperature: float | None = None,
    timeout_seconds: float | None = None,
) -> BaseChatModel:
    """Instantiate a Gemini Developer API chat model via langchain-google-genai."""
    settings = get_settings()
    if not settings.gemini_enabled:
        raise GeminiNotConfiguredError(
            "Gemini AI integration is disabled (GEMINI_ENABLED=false in backend/.env)."
        )

    api_key = settings.gemini_api_key.strip()
    if not api_key:
        raise GeminiNotConfiguredError(
            "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY and GEMINI_MODEL_ID "
            "in backend/.env (obtain a free-tier key from Google AI Studio)."
        )

    chosen_model = (model_id or settings.gemini_model_id).strip()
    if not chosen_model:
        raise GeminiNotConfiguredError(
            "GEMINI_MODEL_ID is not configured. Set GEMINI_MODEL_ID in backend/.env."
        )

    from langchain_google_genai import ChatGoogleGenerativeAI

    level = resolve_thinking_level_for_model(chosen_model, settings)
    kwargs: dict[str, Any] = {
        "model": chosen_model,
        "google_api_key": api_key,
        "temperature": settings.agent_temperature if temperature is None else temperature,
        "timeout": max(3.0, float(timeout_seconds if timeout_seconds is not None else settings.gemini_timeout_seconds)),
        # Never retry the same model repeatedly; failover handles transient errors across backups.
        "max_retries": 1,
    }
    if level is not None:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=level)

    return ChatGoogleGenerativeAI(**kwargs)
