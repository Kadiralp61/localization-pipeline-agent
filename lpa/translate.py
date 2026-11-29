"""Translation providers with batching, parse gate, backoff and idempotent retry.

No request is sent when this module is imported. The Groq path prints an
explicit warning before any text leaves the machine.
"""

from __future__ import annotations

import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, List, Optional

SYSTEM_PROMPT = (
    "You are a game localization translator. Translate English game UI strings "
    "and dialogue subtitles into natural Turkish. Return ONLY a JSON array of "
    "strings in the same order as the input. Keep every placeholder byte-for-byte "
    "({0}, {Name}, %s, <tag>, \\n). Do not add explanations, quotes around the "
    "array, or markdown fences."
)
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
DEFAULT_OLLAMA_MODEL = "qwen2.5:7b-instruct-q4_K_M"
BATCH_SIZE = 40
MAX_ATTEMPTS = 4

# Ollama's `format: json` mode makes this model return an object keyed by source
# instead of the required array. A stronger prompt plus free-form output avoids it.
OLLAMA_SYSTEM_PROMPT = SYSTEM_PROMPT + (
    " Use natural Turkish gaming terms: 'Play' as a menu button is 'Oyna', "
    "'exit game' is 'oyundan çıkmak'. Example input [\"Play\",\"Exit\"] "
    "must produce only [\"Oyna\",\"Çıkış\"]. Never include English words "
    "in the translated output."
)
DEFAULT_OLLAMA_TEMPERATURE = 0.0


@dataclass
class ProviderConfig:
    model: str
    temperature: float = 0.2
    timeout: int = 60
    batch_size: int = BATCH_SIZE


class TranslationError(RuntimeError):
    """Translation failure; ``retry_after`` carries the provider's cooldown."""

    def __init__(self, message: str, retry_after: float = 0.0):
        super().__init__(message)
        self.retry_after = max(0.0, retry_after)


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader; never writes or prints secret values."""
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip().strip('"').strip("'")
            if name and name not in os.environ:
                os.environ[name] = value


def _as_translation_list(parsed, sources: Optional[List[str]]) -> list:
    if isinstance(parsed, list):
        return parsed
    # Some providers force a JSON object keyed by source text. Accept it only
    # when we can restore the original order from the request.
    if isinstance(parsed, dict) and sources is not None:
        missing = [source for source in sources if source not in parsed]
        if missing:
            raise TranslationError(f"JSON object missing {len(missing)} source(s)")
        return [parsed[source] for source in sources]
    raise TranslationError("model response is not a JSON array")


def _extract_json_array(content: str, sources: Optional[List[str]] = None) -> list:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1]
        if text.lstrip().startswith("json"):
            text = text.lstrip()[4:]
    # Models sometimes emit literal control characters inside JSON strings.
    try:
        return _as_translation_list(json.loads(text, strict=False), sources)
    except json.JSONDecodeError:
        pass
    candidates = []
    start, end = text.find("["), text.rfind("]")
    if start >= 0 and end > start:
        candidates.append((start, text[start : end + 1]))
    object_start, object_end = text.find("{"), text.rfind("}")
    if object_start >= 0 and object_end > object_start:
        candidates.append((object_start, text[object_start : object_end + 1]))
    if not candidates:
        raise TranslationError("model response does not contain a JSON array")
    errors = []
    for _, candidate in sorted(candidates):
        try:
            return _as_translation_list(json.loads(candidate, strict=False), sources)
        except (json.JSONDecodeError, TranslationError) as exc:
            errors.append(str(exc))
    raise TranslationError(f"invalid JSON in model response: {errors[-1]}")


def _post_json(url: str, body: dict, headers: dict, timeout: int) -> str:
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            # Groq's edge rejects urllib's default User-Agent with HTTP 403/1010.
            "User-Agent": "Mozilla/5.0 (compatible; LPA/0.1)",
            "Content-Type": "application/json",
            **headers,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        retry_after = 0.0
        header = exc.headers.get("Retry-After") if exc.headers else None
        if header:
            try:
                retry_after = float(header)
            except ValueError:
                pass
        match = re.search(r"try again in\s+([\d.]+)\s*s", detail, re.IGNORECASE)
        if match:
            retry_after = max(retry_after, float(match.group(1)))
        raise TranslationError(f"HTTP {exc.code}: {detail}", retry_after) from exc
    except urllib.error.URLError as exc:
        raise TranslationError(f"network error: {exc.reason}") from exc
    try:
        return payload["choices"][0]["message"]["content"] if "choices" in payload else payload["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise TranslationError("unexpected response shape") from exc


class GroqProvider:
    name = "groq"

    def __init__(self, config: Optional[ProviderConfig] = None):
        self.config = config or ProviderConfig(model=DEFAULT_GROQ_MODEL)

    def translate_batch(self, sources: List[str], notice: Callable[[str], None] | None = None) -> List[str]:
        load_dotenv()
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise TranslationError("GROQ_API_KEY bulunamadı (.env veya ortam değişkeni)")
        if notice:
            notice(
                "UYARI: Bu çağrıda çevrilecek metinler Groq sunucularına gönderilecek. "
                "Anahtar yalnızca .env dosyasında tutuluyor."
            )
        body = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(sources, ensure_ascii=False)},
            ],
            "temperature": self.config.temperature,
            "max_tokens": 8192,
        }
        return _with_retry(
            lambda strict: _post_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {**body, "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT + (" STRICT: valid JSON only." if strict else "")},
                    {"role": "user", "content": json.dumps(sources, ensure_ascii=False)},
                ]},
                {"Authorization": f"Bearer {key}"},
                self.config.timeout,
            ),
            len(sources),
            sources,
        )


class OllamaProvider:
    name = "ollama"

    def __init__(self, config: Optional[ProviderConfig] = None):
        self.config = config or ProviderConfig(
            model=DEFAULT_OLLAMA_MODEL, temperature=DEFAULT_OLLAMA_TEMPERATURE
        )

    def translate_batch(self, sources: List[str], notice: Callable[[str], None] | None = None) -> List[str]:
        def make_body(strict: bool) -> dict:
            prompt = OLLAMA_SYSTEM_PROMPT
            if strict:
                prompt += " STRICT: emit valid JSON only; escape literal newlines as \\n."
            return {
                "model": self.config.model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(sources, ensure_ascii=False)},
                ],
                "options": {"temperature": self.config.temperature},
            }

        return _with_retry(
            lambda strict: _post_json(
                "http://localhost:11434/api/chat",
                make_body(strict),
                {},
                self.config.timeout,
            ),
            len(sources),
            sources,
        )


def _with_retry(
    fetch: Callable[[bool], str], expected: int, sources: Optional[List[str]] = None
) -> List[str]:
    last_error: Optional[Exception] = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            parsed = _extract_json_array(fetch(attempt > 0), sources)
            if len(parsed) != expected:
                raise TranslationError(f"expected {expected} strings, got {len(parsed)}")
            if not all(isinstance(item, str) for item in parsed):
                raise TranslationError("non-string value in model response")
            return parsed
        except TranslationError as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS - 1:
                break
            delay = max(
                (2 ** attempt) + random.uniform(0, 0.5),
                getattr(exc, "retry_after", 0.0) + 0.5,
            )
            time.sleep(delay)
    raise TranslationError(f"translation failed after {MAX_ATTEMPTS} attempts: {last_error}")


def translate_records(
    rows: List[dict],
    provider,
    batch_size: int = BATCH_SIZE,
    notice: Callable[[str], None] | None = None,
    min_interval: float = 0.0,
    on_progress: Callable[[List[dict], int], None] | None = None,
) -> int:
    """Fill missing translations in place. Returns the number of new translations.

    ``min_interval`` spaces out requests to respect per-minute output-token
    limits. ``on_progress`` receives the full row list after every successful
    batch so callers can checkpoint and resume idempotently.
    """
    pending = [row for row in rows if not row.get("translation")]
    filled = 0
    last_call = 0.0
    for start in range(0, len(pending), batch_size):
        if min_interval and last_call:
            remaining = min_interval - (time.monotonic() - last_call)
            if remaining > 0:
                time.sleep(remaining)
        batch = pending[start : start + batch_size]
        results = provider.translate_batch([row["source"] for row in batch], notice)
        last_call = time.monotonic()
        for row, value in zip(batch, results):
            row["translation"] = value
            row["origin"] = provider.name
            filled += 1
        if on_progress:
            on_progress(rows, filled)
    return filled
