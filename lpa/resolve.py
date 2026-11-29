"""Resolve shared string-table slot conflicts with an explicit policy.

The validation gate still rejects conflicts. This command produces a separate,
audited JSONL in which one slot has exactly one translation.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List

ORIGIN_PRIORITY: Dict[str, int] = {
    "reference": 0,
    "manual": 1,
    "groq": 2,
    "ollama": 3,
    "untranslated": 4,
}


@dataclass
class ResolveReport:
    conflicts: int = 0
    changed_rows: int = 0
    lines: List[str] = field(default_factory=list)

    def report(self) -> str:
        return (
            f"{self.conflicts} çakışma çözüldü, {self.changed_rows} satır güncellendi"
        )


def resolve_shared_slots(rows: List[dict], policy: str = "majority") -> ResolveReport:
    if policy != "majority":
        raise ValueError(f"desteklenmeyen çözüm politikası: {policy}")

    report = ResolveReport()
    slots = defaultdict(list)
    for row in rows:
        slots[row["string_index"]].append(row)

    for index, group in sorted(slots.items()):
        choices = Counter(row["translation"] for row in group)
        if len(choices) < 2:
            continue
        report.conflicts += 1

        best_count = max(choices.values())
        tied = [text for text, count in choices.items() if count == best_count]
        tie_broken = False
        if len(tied) > 1:
            tie_broken = True
            tied.sort(
                key=lambda text: min(
                    ORIGIN_PRIORITY.get(row["origin"], 9)
                    for row in group
                    if row["translation"] == text
                )
            )
            if len(tied) > 1:
                first_position = {
                    text: min(i for i, row in enumerate(group) if row["translation"] == text)
                    for text in tied
                }
                tied.sort(key=lambda text: first_position[text])
        chosen = tied[0]

        for row in group:
            if row["translation"] == chosen:
                continue
            row["original_translation"] = row["translation"]
            row["translation"] = chosen
            row["resolution"] = "majority" if not tie_broken else "majority-tie-break"
            report.changed_rows += 1

        reason = "eşitlik: origin/ilk kayıt" if tie_broken else "çoğunluk"
        report.lines.append(
            f"string_index {index} | {reason} | seçilen={chosen!r} | "
            f"adaylar={dict(choices)} | kaynak={group[0]['source'][:100]!r}"
        )
    return report
