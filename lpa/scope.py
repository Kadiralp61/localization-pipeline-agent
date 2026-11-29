"""Decide which strings enter the translation pipeline.

The pilot game contains a profanity-word list and very long EULA documents in
the same .locres as UI text. Neither is a UI string or a dialogue subtitle, so
they are excluded by default and the exclusion is reported on every run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Tuple

from .strings import StringRecord


@dataclass
class ScopeConfig:
    excluded_namespaces: Tuple[str, ...] = ("ProfanityFilterList",)
    max_chars: int = 2000
    min_chars: int = 1
    excluded_source_patterns: Tuple[str, ...] = (
        r"End User License Agreement",
        r"^Last Updated:",
    )
    excluded_key_patterns: Tuple[str, ...] = ()

    def compiled_source_patterns(self):
        return [re.compile(p, re.IGNORECASE) for p in self.excluded_source_patterns]

    def compiled_key_patterns(self):
        return [re.compile(p, re.IGNORECASE) for p in self.excluded_key_patterns]


@dataclass
class ScopeResult:
    included: List[StringRecord] = field(default_factory=list)
    excluded: List[dict] = field(default_factory=list)

    def report(self) -> str:
        lines = [
            f"Kapsama alınan: {len(self.included)}",
            f"Dışlanan: {len(self.excluded)}",
        ]
        reasons: dict = {}
        for item in self.excluded:
            reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
        for reason, count in sorted(reasons.items(), key=lambda x: -x[1]):
            lines.append(f"  - {reason}: {count}")
        return "\n".join(lines)


def apply_scope(records: List[StringRecord], config: ScopeConfig | None = None) -> ScopeResult:
    config = config or ScopeConfig()
    source_patterns = config.compiled_source_patterns()
    key_patterns = config.compiled_key_patterns()
    result = ScopeResult()

    for record in records:
        if record.namespace in config.excluded_namespaces:
            reason = f"namespace excluded: {record.namespace}"
        elif not (config.min_chars <= len(record.source) <= config.max_chars):
            reason = f"length outside {config.min_chars}..{config.max_chars}"
        elif any(pattern.search(record.source) for pattern in source_patterns):
            reason = "legal/long-form document pattern"
        elif any(pattern.search(record.key) for pattern in key_patterns):
            reason = "key excluded by pattern"
        else:
            reason = None

        if reason is None:
            result.included.append(record)
        else:
            result.excluded.append(
                {
                    "id": record.id,
                    "namespace": record.namespace,
                    "key": record.key,
                    "reason": reason,
                    "preview": record.source[:80],
                }
            )
    return result
