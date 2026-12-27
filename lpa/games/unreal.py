"""Unreal Engine 4/5: .pak içindeki .locres dosyalarından Türkçe bir ek paket üretir.

IoStore (.utoc/.ucas) kullanan oyunlarda da .locres dosyaları .pak içinde kalır.
Oyunun kendi paketleri değişmez; ``~mods`` içine tek bir ek paket konur.
"""

from __future__ import annotations

import re
import struct
import tempfile
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Optional, Tuple

from ..locres import (
    LocresError, LocresFile, StringTableItem, UString, encode_unreal_string, parse_locres,
    serialize_locres,
)
from ..pak import PakError, PyUePakAdapter, _install_oodle_stub, no_network
from ..scope import ScopeConfig
from .base import Adapter, GameError, Install, translate_with_progress

PATCH_NAME = "ZZZ_LPA_TR_P.pak"
_LOCRES = re.compile(r"^(.*/Localization/([^/]+))/([^/]+)/([^/]+)\.locres$", re.IGNORECASE)
_PATCH_LEVEL = re.compile(r"_(?:(\d+)_)?p$", re.IGNORECASE)


def full_path(mount: str, name: str) -> str:
    """Paketin bağlanma noktasını katıp ``../../../`` köküne göre yol verir."""
    joined = mount.replace("\\", "/").rstrip("/") + "/" + name.lstrip("/")
    while joined.startswith("../"):
        joined = joined[3:]
    return str(PurePosixPath(joined.lstrip("/")))


def native_culture(data: bytes) -> str:
    """.locmeta içindeki ana dil (sihirli sayı + sürüm + FString)."""
    if len(data) < 21:
        return ""
    length = struct.unpack_from("<i", data, 17)[0]
    if 0 < length < 64:
        return data[21:21 + length].rstrip(b"\0").decode("ascii", "replace")
    if -64 < length < 0:
        return data[21:21 - length * 2].decode("utf-16-le", "replace").rstrip("\0")
    return ""


def pick_locale(locales: List[str], native: str) -> str:
    lowered = {name.lower(): name for name in locales}
    for wanted in ("en", "en-us", "en-gb"):
        if wanted in lowered:
            return lowered[wanted]
    for name in locales:
        if name.lower().startswith("en-"):
            return name
    return lowered.get(native.lower(), sorted(locales)[0])


def rewrite_locres(data: bytes, choose: Callable[[str, str, str], str]) -> Tuple[bytes, int]:
    """Her girdinin metnini ``choose`` ile değiştirir ve sonucu geri okuyarak doğrular.

    Aynı tablo satırını paylaşan girdiler farklı çeviri alırsa yeni satır açılır;
    böylece hiçbir çeviri diğerini ezmez.
    """
    locres = parse_locres(data)
    original = [item.text.value for item in locres.string_table]
    owners: Dict[int, str] = {}
    extra: Dict[Tuple[int, str], int] = {}
    expected = []
    changed = 0
    for namespace in locres.namespaces:
        for entry in namespace.entries:
            index = entry.string_index
            value = choose(namespace.name_text, entry.key_text, original[index])
            expected.append((namespace.name_text, entry.key_text, entry.source_hash, value))
            changed += value != original[index]
            if owners.setdefault(index, value) == value:
                continue
            slot = extra.get((index, value))
            if slot is None:
                slot = len(locres.string_table)
                extra[(index, value)] = slot
                counted = locres.string_table[index].ref_count is not None
                locres.string_table.append(
                    StringTableItem(UString(value, encode_unreal_string(value)), 0 if counted else None)
                )
            for position, step in ((index, -1), (slot, 1)):
                item = locres.string_table[position]
                if item.ref_count is not None:
                    item.ref_count += step
            entry.string_index = slot
    for index, value in owners.items():
        if value != original[index]:
            locres.string_table[index].text.set_value(value)
    output = serialize_locres(locres)
    check: LocresFile = parse_locres(output)
    actual = [(ns.name_text, entry.key_text, entry.source_hash, text) for ns, entry, text in check.iter_entries()]
    if actual != expected:
        raise GameError("Üretilen dil dosyası doğrulanamadı; oyuna dokunulmadı.")
    return output, changed


class UnrealAdapter(Adapter):
    engine = "Unreal Engine"

    @staticmethod
    def _pak_dirs(root: Path) -> List[Path]:
        found = []
        for pattern in ("Content/Paks", "*/Content/Paks", "*/*/Content/Paks"):
            found.extend(path for path in root.glob(pattern) if path.is_dir())
        return found

    @classmethod
    def matches(cls, root: Path) -> bool:
        return any(next(path.rglob("*.pak"), None) for path in cls._pak_dirs(root))

    def note(self) -> str:
        return "Oyunun dil ayarı İngilizce olmalı; Türkçe metinler İngilizcenin yerine geçer."

    def run(self, translator, install: Install, emit) -> int:
        paks_dir = self._pak_dirs(self.root)[0]
        paks = [p for p in paks_dir.rglob("*.pak") if p.name != PATCH_NAME]

        def priority(path: Path):
            match = _PATCH_LEVEL.search(path.stem)
            return (int(match.group(1) or 0) + 1 if match else 0, path.name.lower())

        sources: Dict[str, Tuple[PyUePakAdapter, str]] = {}
        metas: Dict[str, Tuple[PyUePakAdapter, str]] = {}
        locked, version = 0, None
        for path in sorted(paks, key=priority):
            emit("stage", text=f"{path.name} taranıyor")
            try:
                pak = PyUePakAdapter(str(path))
            except PakError as exc:
                raise GameError(f"Kurulum eksik: {exc}") from exc
            except Exception as exc:  # noqa: BLE001 - kütüphane tek tip hata vermiyor
                if "key is required" in str(exc):
                    locked += 1
                emit("log", text=f"{path.name} açılamadı ({exc})")
                continue
            for name in pak.list_files():
                lowered = name.lower()
                if not lowered.endswith((".locres", ".locmeta")):
                    continue
                full = full_path(pak.mount_point, name)
                if full.lower().startswith("engine/"):
                    continue
                if lowered.endswith(".locres"):
                    sources[full] = (pak, name)
                    version = pak.version
                else:
                    metas[str(PurePosixPath(full).parent).lower()] = (pak, name)
        if not sources:
            if locked:
                raise GameError("Bu oyunun paketleri şifreli; metinlerine ulaşılamıyor.")
            raise GameError("Bu oyunda çevrilebilir bir dil dosyası bulunamadı.")

        groups: Dict[Tuple[str, str], Dict[str, str]] = {}
        for full in sources:
            match = _LOCRES.match(full)
            if match:
                folder, _target, locale, name = match.groups()
                groups.setdefault((folder, name), {})[locale] = full

        def load(full: str) -> bytes:
            pak, name = sources[full]
            try:
                return pak.read_file(name)
            except Exception as exc:  # noqa: BLE001
                raise GameError(f"{PurePosixPath(full).name} okunamadı: {exc}") from exc

        jobs = []
        texts: List[str] = []
        scope = ScopeConfig()
        legal = scope.compiled_source_patterns()

        def wanted(namespace: str, text: str) -> bool:
            return (
                namespace not in scope.excluded_namespaces
                and 0 < len(text) <= scope.max_chars
                and not any(pattern.search(text) for pattern in legal)
            )

        ready_turkish = 0
        for (folder, _name), locales in groups.items():
            meta = metas.get(folder.lower())
            native = native_culture(meta[0].read_file(meta[1])) if meta else ""
            source = pick_locale([name for name in locales if name.lower()[:2] != "tr"] or list(locales), native)
            base = self._table(load(locales[source]))
            turkish = next((path for name, path in locales.items() if name.lower() in ("tr", "tr-tr")), None)
            reference = self._table(load(turkish)) if turkish else {}
            ready = {key: value for key, value in reference.items() if value and value != base.get(key)}
            ready_turkish += len(ready)
            targets = {source}
            targets.update(name for name in locales if native and name.lower() == native.lower())
            for locale in sorted(targets):
                data = load(locales[locale])
                jobs.append((locales[locale], data, base, ready))
                for key, text in self._table(data).items():
                    text = base.get(key, text)
                    if key not in ready and wanted(key[0], text):
                        texts.append(text)
        if ready_turkish:
            emit("log", text=f"Oyunun kendi Türkçe çevirisinden {ready_turkish} metin kullanıldı")
        table = translate_with_progress(translator, texts, emit)

        emit("stage", text="Türkçe paket hazırlanıyor")
        output: Dict[str, bytes] = {}
        total = 0
        for full, data, base, ready in jobs:
            def choose(namespace: str, key: str, own: str, base=base, ready=ready) -> str:
                if (namespace, key) in ready:
                    return ready[(namespace, key)]
                text = base.get((namespace, key), own)
                return table.get(text, own) if wanted(namespace, text) else own

            try:
                output[full], changed = rewrite_locres(data, choose)
            except LocresError as exc:
                raise GameError(f"Dil dosyası işlenemedi: {exc}") from exc
            total += changed
        if not total:
            raise GameError("Çevrilecek metin bulunamadı; oyun zaten Türkçe olabilir.")
        relative = (paks_dir / "~mods" / PATCH_NAME).relative_to(self.root).as_posix()
        emit("stage", text="Türkçe paket oyuna kuruluyor")
        install.write_many({relative: build_patch(output, version)})
        if any(paks_dir.glob("*.sig")):
            emit("log", text="Oyun paket imzası kullanıyor; oyun yamayı yüklemezse bu yöntem o oyunda çalışmaz")
        return total

    @staticmethod
    def _table(data: bytes) -> Dict[Tuple[str, str], str]:
        try:
            locres = parse_locres(data)
        except LocresError as exc:
            raise GameError(f"Dil dosyası okunamadı: {exc}") from exc
        return {(ns.name_text, entry.key_text): text for ns, entry, text in locres.iter_entries()}


def build_patch(files: Dict[str, bytes], version: Optional[int]) -> bytes:
    """Dosyaları tek pakete koyar, geri okuyup byte byte karşılaştırır."""
    _install_oodle_stub()
    from pyuepak import PakFile, PakVersion

    pak = PakFile()
    # pyuepak V12 dizinini yazamıyor; yeni motorlar V11 paketlerini de okur.
    pak.set_version(PakVersion(min(int(version or PakVersion.V11), int(PakVersion.V11))))
    for name, data in files.items():
        pak.add_file(name, data)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / PATCH_NAME
        with no_network():
            pak.write(str(path))
        check = PyUePakAdapter(str(path))
        if {name: bytes(check.read_file(name)) for name in check.list_files()} != files:
            raise GameError("Üretilen paket doğrulanamadı; oyuna dokunulmadı.")
        return path.read_bytes()
