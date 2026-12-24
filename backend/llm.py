"""LLM provider abstraction — Ollama (local) primary, Gemini free-tier fallback."""

from __future__ import annotations

import json
import os
import re
from abc import ABC, abstractmethod
from typing import Any, Optional

import httpx

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
# Advisor chat can use a larger local model without slowing import/parser/RAG
OLLAMA_CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL", "llama3:8b")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
# Off by default: customers' bank messages stay on our server. When on, alerts and statement
# lines our own rules cannot read (and import matching text) are sent to the provider above.
BANK_TEXT_AI = os.getenv("BANK_TEXT_AI", "").strip().lower() in {"1", "true", "yes", "on"}
# auto | ollama | gemini
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()


class LLMError(Exception):
    pass


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def available(self) -> bool:
        ...

    @abstractmethod
    def complete(self, system: str, user: str, *, temperature: float = 0.2) -> str:
        ...


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: str | None = None) -> None:
        self.model = (model or OLLAMA_MODEL).strip() or OLLAMA_MODEL

    def available(self) -> bool:
        try:
            with httpx.Client(timeout=2.0) as client:
                r = client.get(f"{OLLAMA_BASE_URL}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    def has_model(self, model: str | None = None) -> bool:
        target = (model or self.model).strip()
        try:
            with httpx.Client(timeout=2.0) as client:
                r = client.get(f"{OLLAMA_BASE_URL}/api/tags")
                if r.status_code != 200:
                    return False
                names = [str(m.get("name") or "") for m in (r.json().get("models") or [])]
                if target in names:
                    return True
                # "llama3:8b" matches installed "llama3:8b" or "llama3:8b-instruct" etc.
                return any(n == target or n.startswith(f"{target}-") for n in names)
        except Exception:
            return False

    def complete(self, system: str, user: str, *, temperature: float = 0.2) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            with httpx.Client(timeout=180.0) as client:
                r = client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
                if r.status_code == 404:
                    detail = r.json().get("error") if r.headers.get("content-type", "").startswith("application/json") else r.text
                    raise LLMError(
                        f"Ollama model '{self.model}' not found ({detail}). "
                        f"Run `ollama pull {self.model}` or set OLLAMA_MODEL / OLLAMA_CHAT_MODEL."
                    )
                r.raise_for_status()
                data = r.json()
                return str(data.get("message", {}).get("content") or "").strip()
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Ollama failed: {exc}") from exc


class GeminiProvider(LLMProvider):
    name = "gemini"

    def available(self) -> bool:
        return bool(GEMINI_API_KEY)

    def complete(self, system: str, user: str, *, temperature: float = 0.2) -> str:
        if not GEMINI_API_KEY:
            raise LLMError("GEMINI_API_KEY is not set")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature},
        }
        try:
            with httpx.Client(timeout=60.0) as client:
                r = client.post(url, json=payload)
                r.raise_for_status()
                data = r.json()
                parts = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                text = "".join(str(p.get("text") or "") for p in parts).strip()
                if not text:
                    raise LLMError("Empty Gemini response")
                return text
        except LLMError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"Gemini failed: {exc}") from exc


def get_provider(
    prefer: str | None = None,
    *,
    ollama_model: str | None = None,
) -> LLMProvider:
    """Resolve provider from prefer / LLM_PROVIDER env.

    ollama_model: optional override (e.g. OLLAMA_CHAT_MODEL for advisor chat).
    """
    choice = (prefer or LLM_PROVIDER or "auto").strip().lower()
    ollama = OllamaProvider(model=ollama_model)
    gemini = GeminiProvider()

    if choice == "ollama":
        if not ollama.available():
            raise LLMError("Ollama is not reachable. Start Ollama or set LLM_PROVIDER=gemini.")
        return ollama
    if choice == "gemini":
        if not gemini.available():
            raise LLMError("GEMINI_API_KEY is not configured.")
        return gemini

    # auto: prefer local
    if ollama.available():
        return ollama
    if gemini.available():
        return gemini
    raise LLMError(
        "No LLM available. Start Ollama locally (preferred) or set GEMINI_API_KEY."
    )


def get_chat_provider(prefer: str | None = None) -> LLMProvider:
    """Provider for advisor chat — larger local model by default."""
    return get_provider(prefer, ollama_model=OLLAMA_CHAT_MODEL)


def provider_status() -> dict[str, Any]:
    ollama = OllamaProvider()
    chat_ollama = OllamaProvider(model=OLLAMA_CHAT_MODEL)
    gemini = GeminiProvider()
    active: Optional[str] = None
    try:
        active = get_provider().name
    except LLMError:
        active = None
    return {
        "configured": LLM_PROVIDER,
        "active": active,
        "ollama": {
            "available": ollama.available(),
            "base_url": OLLAMA_BASE_URL,
            "model": OLLAMA_MODEL,
            "chat_model": OLLAMA_CHAT_MODEL,
            "chat_model_installed": chat_ollama.has_model(OLLAMA_CHAT_MODEL),
        },
        "gemini": {
            "available": gemini.available(),
            "model": GEMINI_MODEL,
            "key_configured": bool(GEMINI_API_KEY),
        },
    }


def extract_json(text: str) -> Any:
    """Best-effort JSON extraction from model output."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        try:
            return json.loads(fence.group(1).strip())
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    start = text.find("[")
    end = text.rfind("]")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            pass
    raise LLMError("Model did not return valid JSON")
