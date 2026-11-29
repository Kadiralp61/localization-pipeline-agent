"""Validation gates. Nothing is packaged unless every error gate passes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List

from .locres import parse_locres, serialize_locres
from .strings import find_placeholders


@dataclass
class ValidationReport:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def report(self) -> str:
        lines = [f"Doğrulama: {'GEÇTİ' if self.ok else 'BAŞARISIZ'}"]
        lines.extend(f"  HATA: {e}" for e in self.errors[:30])
        lines.extend(f"  UYARI: {w}" for w in self.warnings[:30])
        return "\n".join(lines)


def validate_records(records: List[dict]) -> ValidationReport:
    """Validate the translation JSONL schema and linguistic safety gates.

    A string-table slot is one binary value shared by every entry pointing at
    it. Different translations for the same slot would silently overwrite each
    other, so that is an error, not a warning.
    """
    report = ValidationReport()
    seen_ids: set = set()
    slots: Dict[int, List[dict]] = {}

    for number, row in enumerate(records, 1):
        required = ("id", "namespace", "key", "source", "string_index", "translation", "origin")
        missing = [field_name for field_name in required if field_name not in row]
        if missing:
            report.errors.append(f"satır {number}: eksik alanlar {missing}")
            continue
        if row["id"] in seen_ids:
            report.errors.append(f"satır {number}: yinelenen id {row['id']}")
        seen_ids.add(row["id"])

        translation = row["translation"]
        if not translation:
            report.errors.append(f"satır {number}: boş çeviri ({row['id']})")
            continue
        if not isinstance(row["string_index"], int) or row["string_index"] < 0:
            report.errors.append(f"satır {number}: geçersiz string_index")
            continue
        slots.setdefault(row["string_index"], []).append(row)

        source_placeholders = Counter(find_placeholders(row["source"]))
        target_placeholders = Counter(find_placeholders(translation))
        if source_placeholders != target_placeholders:
            report.errors.append(
                f"satır {number}: placeholder değişmiş "
                f"({dict(source_placeholders)} -> {dict(target_placeholders)})"
            )
        if "\r\n" in row["source"] and "\r\n" not in translation and "\n" in row["source"]:
            report.warnings.append(f"satır {number}: satır sonu biçimi değişebilir")

        if len(translation) > max(3000, len(row["source"]) * 3):
            report.warnings.append(f"satır {number}: çeviri kaynaktan çok uzun")
        if len(row.get("shared_scopes", [])) > 1:
            report.warnings.append(
                f"satır {number}: paylaşımlı string farklı namespace'lerde ({row['id']})"
            )

    for index, group in sorted(slots.items()):
        if len(group) < 2:
            continue
        sources = {row["source"] for row in group}
        if len(sources) > 1:
            report.errors.append(
                f"string_index {index}: aynı slota farklı kaynak metinler geliyor "
                f"({len(sources)} varyant)"
            )
        translations = {row["translation"] for row in group}
        if len(translations) > 1:
            preview = "; ".join(
                f"{row['id']}={row['translation'][:40]!r}" for row in group[:4]
            )
            report.errors.append(
                f"string_index {index}: {len(group)} kayıt için {len(translations)} "
                f"farklı çeviri -> {preview}"
            )
    return report


def validate_binary(
    original_bytes: bytes,
    output_bytes: bytes,
    changed_texts: Dict[int, str],
) -> ValidationReport:
    """Prove that only the intended string-table slots changed.

    Reverts the translated slots in the output and requires the reserialized
    bytes to equal the original exactly. This catches structural drift,
    altered hashes, reordered namespaces and encoding changes.
    """
    report = ValidationReport()
    try:
        original = parse_locres(original_bytes)
        output = parse_locres(output_bytes)
    except Exception as exc:  # LocresError and struct errors
        report.errors.append(f"locres ayrıştırılamadı: {exc}")
        return report

    if (original.version, len(original.namespaces), original.entry_count) != (
        output.version,
        len(output.namespaces),
        output.entry_count,
    ):
        report.errors.append("namespace veya girdi sayısı değişti")
    if len(original.string_table) != len(output.string_table):
        report.errors.append("string tablosu boyutu değişti")
        return report

    for index, item in enumerate(original.string_table):
        if index not in changed_texts and item.text.value != output.string_table[index].text.value:
            report.errors.append(f"değişmeyen string {index} farklı")

    for ns_before, ns_after in zip(original.namespaces, output.namespaces):
        if ns_before.name.value != ns_after.name.value:
            report.errors.append(f"namespace adı değişti: {ns_before.name.value!r}")
        for before, after in zip(ns_before.entries, ns_after.entries):
            if (
                before.key.value != after.key.value
                or before.source_hash != after.source_hash
                or before.string_index != after.string_index
            ):
                report.errors.append(f"anahtar/hash/indeks değişti: {before.key.value!r}")

    for index, source_text in changed_texts.items():
        if index < len(output.string_table):
            output.string_table[index].text.set_value(source_text)

    if serialize_locres(output) != original_bytes:
        report.errors.append("değişiklikler geri alındığında orijinal byte'lar geri gelmiyor")
    return report
