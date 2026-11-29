"""Optional reuse of an existing locale as a translation reference.

Generic across games: point --reference-locale at any locale folder inside the
pak (for example ``tr``). Entries whose (namespace, key) pair matches are
filled from that locale; the rest are left for the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .locres import LocresFile
from .strings import StringRecord, make_id

Key = Tuple[str, str]


@dataclass
class ReferenceResult:
    filled: int = 0
    missing: int = 0
    conflicting: int = 0

    def report(self) -> str:
        return (
            f"Referans locale: {self.filled} eşleşme dolduruldu, "
            f"{self.missing} eksik, {self.conflicting} kaynak çakışması"
        )


def build_reference_map(locres: LocresFile) -> Dict[Key, str]:
    result: Dict[Key, str] = {}
    for ns in locres.namespaces:
        for entry in ns.entries:
            result[(ns.name_text, entry.key_text)] = locres.string_table[
                entry.string_index
            ].text.value
    return result


def apply_reference(
    records: List[StringRecord], reference_map: Dict[Key, str]
) -> ReferenceResult:
    result = ReferenceResult()
    for record in records:
        key = (record.namespace, record.key)
        value = reference_map.get(key)
        if value is None:
            result.missing += 1
            continue
        if value == record.source:
            result.conflicting += 1  # reference is identical to source: no gain
            continue
        record.translation = value
        record.origin = "reference"
        result.filled += 1
    return result


def reference_id_map(locres: LocresFile) -> Dict[str, str]:
    """Alias map keyed by the pipeline's stable id."""
    return {
        make_id(ns.name_text, entry.key_text): locres.string_table[
            entry.string_index
        ].text.value
        for ns in locres.namespaces
        for entry in ns.entries
    }
