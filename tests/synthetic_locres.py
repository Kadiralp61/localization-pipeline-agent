"""Tiny synthetic .locres fixtures: no game data, no network.

Checks all four versions for byte-exact roundtrip, translation writes, and
malformed-input rejection.
"""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.locres import (  # noqa: E402
    LOCRES_MAGIC,
    LocresError,
    LocresFile,
    Namespace,
    StringEntry,
    StringTableItem,
    UString,
    encode_unreal_string,
    parse_locres,
    serialize_locres,
)


def make(version: int) -> LocresFile:
    optimized = version >= 2
    compact = version >= 1
    table = [StringTableItem(text=UString("Hello", encode_unreal_string("Hello")), ref_count=2 if optimized else None)]
    entry = StringEntry(
        key=UString("Greet", encode_unreal_string("Greet")),
        key_hash=7 if optimized else None,
        source_hash=123,
        string_index=0 if compact else 0,
    )
    ns = Namespace(
        name=UString("UI", encode_unreal_string("UI")),
        name_hash=9 if optimized else None,
        entries=[entry],
    )
    return LocresFile(
        version=version,
        header_entry_count=1 if optimized else 0,
        namespaces=[ns],
        string_table=table,
    )


def expect_error(name: str, data: bytes) -> None:
    try:
        parse_locres(data)
    except LocresError as exc:
        print(f"  {name}: reddedildi ({exc})")
        return
    raise SystemExit(f"  {name}: HATA bekleniyordu ama kabul edildi")


for version in range(4):
    original = serialize_locres(make(version))
    parsed = parse_locres(original)
    assert parsed.version == version
    assert serialize_locres(parsed) == original, f"v{version} roundtrip farklı"
    assert list(parsed.iter_entries())[0][2] == "Hello"
    parsed.set_translation(0, "Merhaba")
    changed = serialize_locres(parsed)
    assert parse_locres(changed).string_table[0].text.value == "Merhaba"
    assert changed != original
    print(f"v{version}: roundtrip OK ({len(original)} byte), çeviri yazma OK")

print("bozuk girdi kontrolleri:")
expect_error("bozuk magic", LOCRES_MAGIC[:15] + b"\x00" + b"\x00" * 20)
expect_error("desteklenmeyen sürüm", LOCRES_MAGIC + bytes([9]) + b"\x00" * 40)
expect_error("kesik legacy", struct.pack("<i", 2))

valid_v1 = bytearray(serialize_locres(make(1)))
struct.pack_into("<q", valid_v1, 17, 0)  # string-table offset
expect_error("geçersiz tablo ofseti", bytes(valid_v1))

valid_v1_bad_index = bytearray(serialize_locres(make(1)))
struct.pack_into("<i", valid_v1_bad_index, 54, 99)  # entry.string_index
expect_error("tablo dışı string_index", bytes(valid_v1_bad_index))

print("tüm sentetik testler GEÇTİ")
