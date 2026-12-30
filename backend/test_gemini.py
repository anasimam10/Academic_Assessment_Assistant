"""Standalone one-shot connectivity test for the Gemini Developer API.

Usage (from project root or backend/):
    .\\backend\\.venv\\Scripts\\python.exe backend\\test_gemini.py

Does NOT import LangGraph, RAG, ChromaDB, SQLite, or FastAPI.
Makes exactly ONE direct request using the installed `google-genai` SDK.
Never prints or exposes GEMINI_API_KEY.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

PROMPT = "Reply with exactly: Gemini API is working."
DEFAULT_MODEL = "gemini-3.8-flash"
TEST_TIMEOUT_MS = 90_000  # Test-only 90 seconds


def _load_config() -> tuple[str, str]:
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_id = os.getenv("GEMINI_MODEL_ID", "").strip() or DEFAULT_MODEL
    return api_key, model_id


def _redact(text: str, api_key: str) -> str:
    if api_key and api_key in text:
        return text.replace(api_key, "<REDACTED>")
    return text


def main() -> int:
    api_key, model_id = _load_config()
    if not api_key:
        print("ERROR: GEMINI_API_KEY is not set in backend/.env or environment variables.")
        return 1

    print(
        f"Testing Gemini Developer API (model={model_id}, thinking_level=LOW, "
        f"timeout={TEST_TIMEOUT_MS / 1000:.1f}s, retries=1)"
    )
    print(f"Prompt: {PROMPT!r}")
    print("Sending ONE direct request...")

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=TEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )

    config = types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.LOW,
        )
    )

    t0 = time.perf_counter()
    try:
        response = client.models.generate_content(
            model=model_id,
            contents=PROMPT,
            config=config,
        )
        elapsed_s = time.perf_counter() - t0
        text = (getattr(response, "text", None) or "").strip()
        print(f"SUCCESS in {elapsed_s:.2f}s")
        print(f"Response: {text}")
        return 0
    except genai_errors.APIError as exc:
        elapsed_s = time.perf_counter() - t0
        code = getattr(exc, "code", None)
        status_label = getattr(exc, "status", None)
        message = _redact(str(exc), api_key)

        print(f"FAILED in {elapsed_s:.2f}s (error_type={type(exc).__name__}, code={code}, status={status_label})")
        msg_lower = message.lower()
        if code in (401, 403) or "api key" in msg_lower or "invalid" in msg_lower and "key" in msg_lower:
            print("Diagnosis: Invalid or unauthorized GEMINI_API_KEY.")
        elif code == 429 or "resource_exhausted" in msg_lower or "quota" in msg_lower or "rate" in msg_lower:
            print("Diagnosis: Rate limit / quota exceeded (HTTP 429).")
        elif code == 503 or "unavailable" in msg_lower or "overloaded" in msg_lower:
            print("Diagnosis: Gemini service temporarily unavailable or overloaded (HTTP 503).")
        elif code == 504 or "deadline_exceeded" in msg_lower or "timeout" in msg_lower:
            print("Diagnosis: Request timed out (HTTP 504 / DEADLINE_EXCEEDED).")
        else:
            print("Diagnosis: Gemini API error (see details below).")
        print(f"Details: {message}")
        return 2
    except TimeoutError as exc:
        elapsed_s = time.perf_counter() - t0
        print(f"FAILED in {elapsed_s:.2f}s (error_type={type(exc).__name__})")
        print("Diagnosis: Request timed out before Gemini responded.")
        return 3
    except Exception as exc:
        elapsed_s = time.perf_counter() - t0
        message = _redact(str(exc), api_key)
        print(f"FAILED in {elapsed_s:.2f}s (error_type={type(exc).__name__})")
        if "timeout" in message.lower() or "timed out" in message.lower():
            print("Diagnosis: Network/client request timed out before Gemini responded.")
        else:
            print(f"Details: {message}")
        return 4


if __name__ == "__main__":
    sys.exit(main())
