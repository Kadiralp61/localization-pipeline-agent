"""Her dilden Türkçeye çeviri: yer tutucu koruması, terim sözlüğü ve çeviri belleği.

Üç sağlayıcı vardır: ``google`` (anahtarsız, varsayılan), ``groq`` ve ``ollama``.
Yer tutucular ({0}, %s, <b>, \\V[1] ...) çeviriden önce ``<x0/>`` biçiminde
işaretlenir ve sonra geri konur; işaretlerden biri bozulursa metin parçalara
bölünerek çevrilir. Bu yüzden oyunun kullandığı kodlar asla değişmez.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .glossary import lookup
from .translate import (
    DEFAULT_GROQ_MODEL,
    DEFAULT_OLLAMA_MODEL,
    TranslationError,
    _post_json,
    _with_retry,
    load_dotenv,
)

PROVIDERS = ("google", "groq", "ollama")

_PROTECTED = re.compile(
    r"""
      \|(?:plural|gender|ordinal|hpp)\([^)]*\)   # Unreal çoğul/cinsiyet biçimleri
    | \{[^{}]*\}                                 # {0}, {Name}, {b}
    | <[^<>\n]{1,200}>                           # <b>, </>, <color=#fff>
    | \$\{?[A-Za-z_][A-Za-z0-9_]*\}?             # $name
    | %(?:\d+\$)?[-+\#0-9.]*l{0,2}[sdfxXuci](?![A-Za-z])   # %s, %1$d
    | %\([A-Za-z_]\w*\)[sdf]                     # %(name)s
    | %\d+                                       # %1
    | \\[A-Za-z]+\[[^\]\n]*\]                    # \V[1], \C[2]
    | \\[A-Za-z]+<[^>\n]*>                       # \n<Ad>
    | \\[{}.|!><^$\\GgntrR]                      # \!, \., \n (yazıyla)
    | \r\n|\r|\n
    """,
    re.VERBOSE,
)
_BRACKETS = re.compile(r"\[[^\[\]\n]+\]")
_MARK = re.compile(r"<\s*[xX]\s*(\d+)\s*/?\s*>")
_IDENTIFIER = re.compile(r"^(?:[A-Za-z]+[_/\\.][\w/\\.\-]*|[a-z]+[A-Z]\w*|https?://\S+|\S+@\S+\.\w+)$")

_ASCII_TR = str.maketrans("ğĞşŞıİ", "gGsSiI")


def simplify_turkish(text: str) -> str:
    """Yazı tipinde bulunmayabilen harfleri sadeleştirir (ü, ö, ç kalır)."""
    return text.translate(_ASCII_TR)


def needs_translation(text: str) -> bool:
    bare = _PROTECTED.sub(" ", text).strip()
    if sum(ch.isalpha() for ch in bare) < 1:
        return False
    if len(bare) == 1 and bare.isascii():
        return False  # tuş adı
    return not _IDENTIFIER.match(bare)


def protect(text: str, brackets: bool = False) -> Tuple[str, List[str]]:
    tokens: List[str] = []

    def mark(match: re.Match) -> str:
        tokens.append(match.group(0))
        return f"<x{len(tokens) - 1}/>"

    pattern = _PROTECTED
    if brackets:
        pattern = re.compile(_PROTECTED.pattern + "|" + _BRACKETS.pattern, re.VERBOSE)
    return pattern.sub(mark, text), tokens


def restore(text: str, tokens: Sequence[str]) -> Optional[str]:
    """İşaretleri geri koyar; eksik ya da fazla işaret varsa None döner."""
    found = Counter(int(m) for m in _MARK.findall(text))
    if found != Counter(range(len(tokens))):
        return None
    return _MARK.sub(lambda m: tokens[int(m.group(1))], text)


def polish(source: str, value: str) -> str:
    """Çeviri servisinin bıraktığı küçük kusurları düzeltir."""
    if " \n" not in source:
        value = re.sub(r" +(?=\r?\n)", "", value)
    first = source.strip()[:1]
    if value[:1].islower() and first.isalpha() and not first.islower():
        # Japonca/Çince gibi büyük harfi olmayan dillerde etiketler küçük harfle dönebiliyor.
        value = ("İ" if value[0] == "i" else value[0].upper()) + value[1:]
    return value


class GoogleBackend:
    """Google Çeviri'nin herkese açık (anahtarsız, resmî olmayan) uç noktası."""

    name = "google"
    max_chars = 3500
    max_items = 60
    workers = 2
    URL = "https://translate.googleapis.com/translate_a/single?client=gtx&dt=t&tl=tr&sl="

    def _call(self, text: str, lang: str) -> Tuple[str, str]:
        request = urllib.request.Request(
            self.URL + urllib.parse.quote(lang),
            data=urllib.parse.urlencode({"q": text}).encode("ascii"),
            headers={"User-Agent": "Mozilla/5.0"},
        )
        delay = 2.0
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                return "".join(part[0] or "" for part in payload[0] or []), payload[2] or "auto"
            except (urllib.error.URLError, OSError, ValueError, IndexError, TypeError) as exc:
                if attempt == 4:
                    raise TranslationError(
                        "Google Çeviri yanıt vermiyor. İnternet bağlantını kontrol et ya da "
                        "birkaç dakika sonra yeniden dene; çevrilen kısım saklandı. "
                        f"({exc})"
                    ) from exc
                time.sleep(delay)
                delay *= 2
        raise AssertionError

    def detect(self, sample: str) -> str:
        return self._call(sample[:1500], "auto")[1]

    def translate(self, texts: List[str], lang: str) -> List[str]:
        # Her metin tek satırdır (satır sonları işaretlenmiştir).
        lines = self._call("\n".join(texts), lang)[0].split("\n")
        if len(lines) != len(texts):
            if len(texts) == 1:
                return [" ".join(lines)]
            lines = [self._call(text, lang)[0].replace("\n", " ") for text in texts]
        return lines


class LlmBackend:
    max_chars = 3000
    max_items = 40
    workers = 1
    PROMPT = (
        "You are a professional video game localizer. Translate each string from its source "
        "language into natural, idiomatic Turkish. Strings are game UI labels and subtitles. "
        "Tokens such as <x0/> are placeholders: keep every one exactly once. Keep character "
        "names unchanged. Return ONLY a JSON array of strings, same length and order."
    )

    def __init__(self, name: str):
        self.name = name
        self._last = 0.0
        if name == "groq":
            import os

            load_dotenv(str(Path(__file__).resolve().parents[1] / ".env"))
            self.key = os.environ.get("GROQ_API_KEY", "")
            self.model = os.environ.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL
            if not self.key:
                raise TranslationError("Groq anahtarı yok. Ayarlardan Google'ı seç ya da .env dosyasına anahtar ekle.")

    def detect(self, sample: str) -> str:
        return "auto"

    def _fetch(self, texts: List[str], strict: bool) -> str:
        messages = [
            {"role": "system", "content": self.PROMPT + (" Output valid JSON only." if strict else "")},
            {"role": "user", "content": json.dumps(texts, ensure_ascii=False)},
        ]
        if self.name == "groq":
            return _post_json(
                "https://api.groq.com/openai/v1/chat/completions",
                {"model": self.model, "messages": messages, "temperature": 0.2, "max_tokens": 8192},
                {"Authorization": f"Bearer {self.key}"},
                90,
            )
        return _post_json(
            "http://127.0.0.1:11434/api/chat",
            {"model": DEFAULT_OLLAMA_MODEL, "stream": False, "messages": messages, "options": {"temperature": 0}},
            {},
            300,
        )

    def translate(self, texts: List[str], lang: str) -> List[str]:
        if self.name == "groq" and self._last and len(texts) > 1:
            # Ücretsiz hesapların dakikalık çıktı sınırı için tempo.
            time.sleep(max(0.0, 30.0 - (time.monotonic() - self._last)))
        try:
            return _with_retry(lambda strict: self._fetch(texts, strict), len(texts), texts)
        finally:
            self._last = time.monotonic()


def make_backend(provider: str):
    if provider == "google":
        return GoogleBackend()
    if provider in ("groq", "ollama"):
        return LlmBackend(provider)
    raise ValueError(f"bilinmeyen çeviri sağlayıcısı: {provider}")


class Translator:
    """Metin listesini Türkçeye çevirir; sonuçları diskteki belleğe yazar."""

    def __init__(self, provider: str = "google", memory: Optional[Path] = None, backend=None, simplify: bool = False):
        self.backend = backend or make_backend(provider)
        self.simplify = simplify
        self.lang = "auto"
        self._lock = threading.Lock()
        if memory is not None:
            Path(memory).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(memory or ":memory:"), check_same_thread=False, timeout=30)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS ceviri (saglayici TEXT, kaynak TEXT, tr TEXT, PRIMARY KEY (saglayici, kaynak))"
        )

    def close(self) -> None:
        self._db.close()

    def _cached(self, source: str) -> Optional[str]:
        with self._lock:
            row = self._db.execute(
                "SELECT tr FROM ceviri WHERE saglayici=? AND kaynak=?", (self.backend.name, source)
            ).fetchone()
        return row[0] if row else None

    def _store(self, pairs: Iterable[Tuple[str, str]]) -> None:
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO ceviri VALUES (?,?,?)",
                [(self.backend.name, source, value) for source, value in pairs],
            )
            self._db.commit()

    def detect_language(self, texts: Sequence[str]) -> str:
        """Kaynak dili kısa etiketlerden değil, en uzun metinlerden bulur."""
        sample = sorted(set(texts), key=len, reverse=True)[:12]
        joined = "\n".join(_PROTECTED.sub(" ", text)[:200] for text in sample)
        self.lang = self.backend.detect(joined) if joined.strip() else "auto"
        return self.lang

    def _by_segments(self, masked: str, tokens: Sequence[str]) -> str:
        parts = re.split(r"(<x\d+/>)", masked)
        out = []
        for part in parts:
            mark = _MARK.fullmatch(part)
            if mark:
                out.append(tokens[int(mark.group(1))])
            elif any(ch.isalpha() for ch in part):
                core = part.strip()
                lead = part[: len(part) - len(part.lstrip())]
                tail = part[len(part.rstrip()):]
                value = _MARK.sub("", self.backend.translate([core], self.lang)[0]).strip()
                out.append(lead + value + tail)
            else:
                out.append(part)
        return "".join(out)

    def _batch(self, batch: List[Tuple[str, str, List[str]]]) -> List[Tuple[str, str]]:
        answers = self.backend.translate([masked.strip() for _, masked, _ in batch], self.lang)
        pairs = []
        for (source, masked, tokens), answer in zip(batch, answers):
            value = restore(answer.strip(), tokens)
            if value is None or not value.strip():
                value = self._by_segments(masked.strip(), tokens)
            # Baştaki/sondaki boşluk oyun arayüzünde anlam taşıyabilir.
            lead = masked[: len(masked) - len(masked.lstrip())]
            tail = masked[len(masked.rstrip()):]
            pairs.append((source, lead + polish(source, value) + tail))
        self._store(pairs)
        return pairs

    def translate(
        self,
        texts: Iterable[str],
        progress: Callable[..., None] = lambda done, total, pair=None: None,
        brackets: bool = False,
    ) -> Dict[str, str]:
        unique = [text for text in dict.fromkeys(texts) if lookup(text) or needs_translation(text)]
        result: Dict[str, str] = {}
        pending = []
        if self.lang == "auto" and unique:
            self.detect_language(unique)
        for text in unique:
            ready = lookup(text) if self.lang in ("en", "auto") else None
            ready = ready or self._cached(text)
            if ready is not None:
                result[text] = ready
            else:
                pending.append((text, *protect(text, brackets)))

        batches: List[list] = []
        size = 0
        for item in pending:
            if not batches or size + len(item[1]) > self.backend.max_chars or len(batches[-1]) >= self.backend.max_items:
                batches.append([])
                size = 0
            batches[-1].append(item)
            size += len(item[1]) + 1

        total = len(unique)
        progress(len(result), total)
        with ThreadPoolExecutor(max_workers=self.backend.workers) as pool:
            futures = [pool.submit(self._batch, batch) for batch in batches]
            try:
                for future in futures:
                    pairs = future.result()
                    result.update(pairs)
                    progress(len(result), total, max(pairs, key=lambda pair: min(len(pair[0]), 90)))
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
        if self.simplify:
            result = {key: simplify_turkish(value) for key, value in result.items()}
        return result
