"""Conversion between .locres data and the pipeline's JSONL interchange format.

JSONL record schema:
    id            stable sha256(namespace + key), 16 hex chars
    namespace     locres namespace
    key           locres key (often a hash string in optimized files)
    source        current localized text (English for en.locres)
    context       namespace/category description
    timing        optional subtitle timing; null when the source has none
    string_index  string-table index used to write the translation back
    source_hash   upstream hash of the source string, preserved verbatim
    shared_refs   how many entries point at the same string-table slot
    shared_scopes namespaces sharing that slot (context-collision signal)
    translation   proposed Turkish text; null until filled
    origin        "untranslated" | "reference" | "model" | "manual"
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Dict, Iterable, List, Optional

from .locres import LocresFile

PLACEHOLDER_PATTERNS = (
    re.compile(r"\{\d+\}"),                 # {0}, {1}
    re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}"),  # {PlayerName}
    re.compile(r"%[-+#0-9.]*[sdfxXulc]"),   # printf-style
    re.compile(r"<\/?[A-Za-z][^>]*>"),      # rich-text tags
    re.compile(r"\\n|\\r|\\t"),             # escaped control chars
)


@dataclass
class StringRecord:
    id: str
    namespace: str
    key: str
    source: str
    context: str
    timing: Optional[str]
    string_index: int
    source_hash: int
    shared_refs: int
    shared_scopes: List[str]
    translation: Optional[str] = None
    origin: str = "untranslated"


def make_id(namespace: str, key: str) -> str:
    payload = f"{namespace}\x1f{key}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def find_placeholders(text: str) -> List[str]:
    found: List[str] = []
    for pattern in PLACEHOLDER_PATTERNS:
        found.extend(pattern.findall(text))
    return found


def extract_strings(locres: LocresFile) -> List[StringRecord]:
    refs: Dict[int, List[str]] = {}
    for ns in locres.namespaces:
        for entry in ns.entries:
            refs.setdefault(entry.string_index, []).append(ns.name_text or "(default)")

    records: List[StringRecord] = []
    for ns in locres.namespaces:
        for entry in ns.entries:
            index = entry.string_index
            scopes = sorted(set(refs.get(index, [])))
            records.append(
                StringRecord(
                    id=make_id(ns.name_text, entry.key_text),
                    namespace=ns.name_text,
                    key=entry.key_text,
                    source=locres.string_table[index].text.value,
                    context=f"namespace={ns.name_text or '(default)'}",
                    timing=None,
                    string_index=index,
                    source_hash=entry.source_hash,
                    shared_refs=len(refs.get(index, [])),
                    shared_scopes=scopes,
                )
            )
    return records


def write_jsonl(records: Iterable[StringRecord], path: str) -> int:
    count = 0
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for record in records:
            fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
            count += 1
    return count


def read_jsonl(path: str) -> List[dict]:
    rows: List[dict] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at line {line_no}: {exc}") from exc
    return rows
