"""Unreal Engine TextLocalizationResource (.locres) reader and writer.

Supports the four upstream versions:

    0 Legacy     - no magic header, inline localized strings
    1 Compact    - magic header + string table, no hashes or refcounts
    2 Optimized  - CRC32 hashes, refcounts
    3 Optimized_CityHash64_UTF16

The writer is byte-exact for unmodified files: every string keeps its original
serialized bytes until its value is explicitly changed. This is what makes the
validation gate ("unchanged fields must be byte-identical") possible.

Format reference (read from public source, not from the game):
    https://github.com/akintos/UnrealLocres/blob/master/LocresLib/LocresFile.cs
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import List, Optional

LOCRES_MAGIC = bytes.fromhex("0E147475674A03FC4A15909DC3377F1B")
_STRING_TABLE_OFFSET_POS = 17

VERSION_LEGACY = 0
VERSION_COMPACT = 1
VERSION_OPTIMIZED = 2
VERSION_OPTIMIZED_CITYHASH64_UTF16 = 3
SUPPORTED_VERSIONS = (0, 1, 2, 3)


class LocresError(ValueError):
    """Raised when a .locres file cannot be parsed safely."""


@dataclass
class UString:
    """An Unreal FString: value plus its exact original serialization.

    Untouched strings are written back verbatim. Only ``set_value`` re-encodes,
    which is what keeps unmodified fields byte-identical.
    """

    value: str
    raw: bytes

    def set_value(self, value: str) -> None:
        self.value = value
        self.raw = encode_unreal_string(value)

    def serialized(self) -> bytes:
        return self.raw


@dataclass
class StringEntry:
    key: UString
    key_hash: Optional[int]
    source_hash: int
    string_index: int

    @property
    def key_text(self) -> str:
        return self.key.value


@dataclass
class Namespace:
    name: UString
    name_hash: Optional[int]
    entries: List[StringEntry] = field(default_factory=list)

    @property
    def name_text(self) -> str:
        return self.name.value


@dataclass
class StringTableItem:
    text: UString
    ref_count: Optional[int]


@dataclass
class LocresFile:
    version: int
    header_entry_count: int
    namespaces: List[Namespace] = field(default_factory=list)
    string_table: List[StringTableItem] = field(default_factory=list)
    trailer: bytes = b""

    @property
    def entry_count(self) -> int:
        return sum(len(ns.entries) for ns in self.namespaces)

    def iter_entries(self):
        """Yield (namespace, entry, localized_text) triples."""
        for ns in self.namespaces:
            for entry in ns.entries:
                yield ns, entry, self.string_table[entry.string_index].text.value

    def set_translation(self, string_index: int, value: str) -> None:
        self.string_table[string_index].text.set_value(value)


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def _take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise LocresError(f"unexpected EOF at {self.pos}, need {n} bytes")
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def u8(self) -> int:
        return self._take(1)[0]

    def i32(self) -> int:
        return struct.unpack("<i", self._take(4))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self._take(4))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self._take(8))[0]

    def ustring(self) -> UString:
        start = self.pos
        length = self.i32()
        if length > 0:
            payload = self._take(length)
            try:
                value = payload.decode("ascii").rstrip("\x00")
            except UnicodeDecodeError:
                # Some cookers store Latin-1 text in the single-byte form.
                value = payload.decode("latin-1").rstrip("\x00")
        elif length < 0:
            payload = self._take(-length * 2)
            try:
                value = payload.decode("utf-16-le").rstrip("\x00")
            except UnicodeDecodeError as exc:
                raise LocresError(f"invalid UTF-16 FString at {start}") from exc
        else:
            value = ""
        return UString(value=value, raw=self.data[start : self.pos])


def encode_unreal_string(value: str) -> bytes:
    """Encode str as an Unreal FString (ASCII when possible, else UTF-16LE)."""
    if value == "":
        return struct.pack("<i", 0)
    try:
        payload = value.encode("ascii") + b"\x00"
        return struct.pack("<i", len(payload)) + payload
    except UnicodeEncodeError:
        payload = value.encode("utf-16-le") + b"\x00\x00"
        return struct.pack("<i", -(len(payload) // 2)) + payload


def _check_counts(namespace_count: int, key_count: int) -> None:
    if namespace_count < 0 or namespace_count > 100_000:
        raise LocresError(f"implausible namespace count: {namespace_count}")
    if key_count < 0 or key_count > 1_000_000:
        raise LocresError(f"implausible key count: {key_count}")


def parse_locres(data: bytes) -> LocresFile:
    reader = _Reader(data)
    has_magic = len(data) >= 16 and data[:16] == LOCRES_MAGIC

    if has_magic:
        reader.pos = 16
        version = reader.u8()
        if version not in SUPPORTED_VERSIONS:
            raise LocresError(f"unsupported locres version: {version}")
        if version == VERSION_LEGACY:
            raise LocresError("legacy locres must not have a magic header")
    else:
        # Upstream Legacy format: no magic, no version byte, no string table.
        version = VERSION_LEGACY

    optimized = version >= VERSION_OPTIMIZED
    compact = version >= VERSION_COMPACT
    locres = LocresFile(version=version, header_entry_count=0)

    if version == VERSION_LEGACY:
        namespace_count = reader.i32()
        _check_counts(namespace_count, 0)
        for _ in range(namespace_count):
            name = reader.ustring()
            key_count = reader.i32()
            _check_counts(namespace_count, key_count)
            ns = Namespace(name=name, name_hash=None)
            for _ in range(key_count):
                key = reader.ustring()
                source_hash = reader.u32()
                value = reader.ustring()
                index = len(locres.string_table)
                locres.string_table.append(StringTableItem(text=value, ref_count=1))
                ns.entries.append(
                    StringEntry(
                        key=key,
                        key_hash=None,
                        source_hash=source_hash,
                        string_index=index,
                    )
                )
            locres.namespaces.append(ns)
        locres.header_entry_count = locres.entry_count
        locres.trailer = data[reader.pos :]
        return locres

    string_table_offset = reader.i64()
    header_entry_count = reader.i32() if optimized else 0
    namespace_count = reader.i32()
    _check_counts(namespace_count, 0)
    locres.header_entry_count = header_entry_count

    for _ in range(namespace_count):
        name_hash = reader.u32() if optimized else None
        name = reader.ustring()
        key_count = reader.i32()
        _check_counts(namespace_count, key_count)
        ns = Namespace(name=name, name_hash=name_hash)
        for _ in range(key_count):
            key_hash = reader.u32() if optimized else None
            key = reader.ustring()
            source_hash = reader.u32()
            string_index = reader.i32() if compact else -1
            ns.entries.append(
                StringEntry(
                    key=key,
                    key_hash=key_hash,
                    source_hash=source_hash,
                    string_index=string_index,
                )
            )
        locres.namespaces.append(ns)

    if string_table_offset < reader.pos or string_table_offset > len(data):
        raise LocresError(
            f"invalid string table offset {string_table_offset} (reader at {reader.pos})"
        )
    reader.pos = string_table_offset
    table_count = reader.i32()
    if table_count < 0 or table_count > 1_000_000:
        raise LocresError(f"implausible string table count: {table_count}")
    for _ in range(table_count):
        text = reader.ustring()
        ref_count = reader.i32() if optimized else None
        locres.string_table.append(StringTableItem(text=text, ref_count=ref_count))

    locres.trailer = data[reader.pos :]
    for ns in locres.namespaces:
        for entry in ns.entries:
            if compact and not (0 <= entry.string_index < len(locres.string_table)):
                raise LocresError(f"string index out of range for key {entry.key_text!r}")
    return locres


def serialize_locres(locres: LocresFile) -> bytes:
    if locres.version not in SUPPORTED_VERSIONS:
        raise LocresError(f"unsupported locres version: {locres.version}")

    if locres.version == VERSION_LEGACY:
        out = bytearray()
        out.extend(struct.pack("<i", len(locres.namespaces)))
        for ns in locres.namespaces:
            out.extend(ns.name.serialized())
            out.extend(struct.pack("<i", len(ns.entries)))
            for entry in ns.entries:
                out.extend(entry.key.serialized())
                out.extend(struct.pack("<I", entry.source_hash))
                out.extend(locres.string_table[entry.string_index].text.serialized())
        out.extend(locres.trailer)
        return bytes(out)

    optimized = locres.version >= VERSION_OPTIMIZED
    compact = locres.version >= VERSION_COMPACT

    out = bytearray()
    out.extend(LOCRES_MAGIC)
    out.append(locres.version)
    out.extend(b"\x00" * 8)  # patched after the string table position is known
    if optimized:
        out.extend(struct.pack("<i", locres.header_entry_count))
    out.extend(struct.pack("<i", len(locres.namespaces)))

    for ns in locres.namespaces:
        if optimized:
            out.extend(struct.pack("<I", ns.name_hash or 0))
        out.extend(ns.name.serialized())
        out.extend(struct.pack("<i", len(ns.entries)))
        for entry in ns.entries:
            if optimized:
                out.extend(struct.pack("<I", entry.key_hash or 0))
            out.extend(entry.key.serialized())
            out.extend(struct.pack("<I", entry.source_hash))
            if compact:
                out.extend(struct.pack("<i", entry.string_index))

    string_table_offset = len(out)
    out.extend(struct.pack("<i", len(locres.string_table)))
    for item in locres.string_table:
        out.extend(item.text.serialized())
        if optimized:
            out.extend(struct.pack("<i", item.ref_count or 0))
    out.extend(locres.trailer)

    struct.pack_into("<q", out, _STRING_TABLE_OFFSET_POS, string_table_offset)
    return bytes(out)
