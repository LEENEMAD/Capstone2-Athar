"""
Phase 5 - language model clients.

Providers, chosen with ATHAR_LLM_PROVIDER:
  ollama      local Ollama server, native API (recommended for local runs).
              Forces JSON output and sets the context window, which the
              OpenAI-compatible endpoint cannot do. (OLLAMA_BASE_URL, OLLAMA_NUM_CTX)
  anthropic   Anthropic Messages API  (needs ANTHROPIC_API_KEY)
  openai      any OpenAI-compatible /chat/completions endpoint
              (OPENAI_API_KEY, OPENAI_BASE_URL)

ATHAR_LLM_MODEL picks the model. Keys are read from the environment (or a local
.env file, which .gitignore already excludes) and are never logged or written
to any output file. Temperature is 0 so runs are as repeatable as the provider
allows; the exact model and prompts are recorded in the run manifest.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .evidence import ROOT


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env reader so no extra dependency is needed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class LLMError(RuntimeError):
    pass


class LLMTimeoutError(LLMError):
    """The provider did not return before the configured request deadline."""
    pass


class LLMClient:
    name = "base"
    model = ""

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        raise NotImplementedError

    def complete_json(self, system: str, user: str, max_tokens: int = 1500) -> dict:
        text = self.complete(system, user, max_tokens)
        return extract_json(text)


def extract_json(text: str) -> dict:
    """Parse the first JSON value in a model reply (tolerates ```json fences).
    A top-level array is returned as {"items": [...]} so callers always get a dict."""
    cleaned = re.sub(r"```(?:json)?", "", text or "").strip()
    starts = [i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0]
    if not starts:
        raise LLMError("model reply contained no JSON")
    start = min(starts)
    if cleaned[start] == "[":
        try:
            value, _ = json.JSONDecoder().raw_decode(cleaned[start:])
            return {"items": value}
        except json.JSONDecodeError:
            start = cleaned.find("{")
            if start < 0:
                raise LLMError("model reply contained malformed JSON") from None
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(cleaned[start:], start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start:i + 1])
    raise LLMError("model reply contained an unterminated JSON object")


def _post(url: str, headers: dict, body: dict, timeout: int = 120) -> dict:
    data = json.dumps(body).encode()
    for attempt in range(5):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as err:
            if err.code in (429, 500, 502, 503, 529) and attempt < 4:
                time.sleep(2 ** attempt * 2)
                continue
            detail = err.read().decode(errors="replace")[:300]
            raise LLMError(f"HTTP {err.code} from model provider: {detail}") from None
        except TimeoutError as err:
            # Timeouts may surface as raw TimeoutError instead of URLError.
            # Do not retry a stalled 7B generation for another full timeout.
            raise LLMTimeoutError(f"model request timed out after {timeout}s: {err}") from None
        except urllib.error.URLError as err:
            if isinstance(getattr(err, "reason", None), TimeoutError):
                raise LLMTimeoutError(f"model request timed out after {timeout}s: {err.reason}") from None
            if attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise LLMError(f"could not reach model provider: {err.reason}") from None
    raise LLMError("model provider kept failing")


class AnthropicClient(LLMClient):
    name = "anthropic"

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self._key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not self._key:
            raise LLMError("ANTHROPIC_API_KEY is not set")

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        reply = _post(
            "https://api.anthropic.com/v1/messages",
            {"content-type": "application/json", "x-api-key": self._key,
             "anthropic-version": "2023-06-01"},
            {"model": self.model, "max_tokens": max_tokens, "temperature": 0,
             "system": system, "messages": [{"role": "user", "content": user}]},
        )
        return "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")


class OpenAICompatibleClient(LLMClient):
    name = "openai"

    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None):
        self.model = model
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self._key = api_key or os.environ.get("OPENAI_API_KEY", "")

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        headers = {"content-type": "application/json"}
        if self._key:
            headers["authorization"] = f"Bearer {self._key}"
        reply = _post(
            f"{self.base_url}/chat/completions", headers,
            {"model": self.model, "temperature": 0, "max_tokens": max_tokens,
             "messages": [{"role": "system", "content": system},
                          {"role": "user", "content": user}]},
        )
        return reply["choices"][0]["message"]["content"] or ""


class OllamaClient(LLMClient):
    """Ollama's native /api/chat. Unlike its OpenAI-compatible endpoint, it lets us
    force valid JSON (format=json) and raise the context window: Ollama's default
    window is small, and a prompt with several abstracts would otherwise be cut,
    dropping the instructions at the top."""
    name = "ollama"

    def __init__(self, model: str, base_url: str | None = None, num_ctx: int | None = None):
        self.model = model
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
        self.num_ctx = int(num_ctx or os.environ.get("OLLAMA_NUM_CTX") or 16384)

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        reply = _post(
            f"{self.base_url}/api/chat", {"content-type": "application/json"},
            {"model": self.model, "stream": False, "format": "json",
             "options": {"temperature": 0, "num_ctx": self.num_ctx, "num_predict": max_tokens},
             "messages": [{"role": "system", "content": system},
                          {"role": "user", "content": user}]},
            timeout=int(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "600")),
        )
        return (reply.get("message") or {}).get("content", "")


class FunctionClient(LLMClient):
    """Wraps a Python function; used by the tests and the security evaluation."""
    name = "function"

    def __init__(self, fn: Callable[[str, str], str], model: str = "fake"):
        self.fn, self.model = fn, model

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        return self.fn(system, user)


def client_from_env() -> LLMClient:
    load_dotenv()
    provider = os.environ.get("ATHAR_LLM_PROVIDER", "").lower()
    model = os.environ.get("ATHAR_LLM_MODEL", "")
    if not provider or not model:
        raise LLMError("Set ATHAR_LLM_PROVIDER (ollama, anthropic or openai) and ATHAR_LLM_MODEL. See src/phase5/README.md.")
    if provider == "ollama":
        return OllamaClient(model)
    if provider == "anthropic":
        return AnthropicClient(model)
    if provider == "openai":
        return OpenAICompatibleClient(model)
    raise LLMError(f"unknown ATHAR_LLM_PROVIDER '{provider}'")
