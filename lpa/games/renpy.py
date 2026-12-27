"""Ren'Py: derlenmiş betiklerden (.rpyc) metin çıkarır, resmî çeviri düzeneğiyle geri verir.

Oyunun hiçbir dosyası değişmez; ``game/tl/lpa_tr`` ve ``game/zzz_lpa_tr.*`` eklenir.
.rpyc ve .rpa içindeki pickle verisi, hiçbir gerçek sınıfı çalıştırmayan
kısıtlı bir okuyucuyla açılır.
"""

from __future__ import annotations

import ast
import io
import json
import pickle
import re
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, Iterator, List, Set, Tuple

from .base import Adapter, GameError, Install, translate_with_progress

LANGUAGE = "lpa_tr"
_LITERAL = r"""u?(?:\"\"\"(?:\\.|[^\\])*?\"\"\"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')"""
_MARKED = re.compile(r"(?<![\w.])_{1,2}\(\s*(" + _LITERAL + r")\s*\)", re.DOTALL)
_ONLY_LITERAL = re.compile(r"\s*(" + _LITERAL + r")\s*", re.DOTALL)
_FILE_LIKE = re.compile(r"^[\w/\\. -]+\.\w{2,4}$")
_RPY_SAY = re.compile(r'^\s+(?:[A-Za-z_][\w.]*(?:\s+[\w@-]+)*\s+|"[^"\n]*"\s+)?("(?:\\.|[^"\\\n])*")\s*(?:with\s+\w+|nointeract|\(.*\))?\s*(?:#.*)?$')
_RPY_CHOICE = re.compile(r'^\s+("(?:\\.|[^"\\\n])*")\s*(?:if\s+.+)?:\s*(?:#.*)?$')
_RPY_SCREEN = re.compile(r'^\s*(?:text|textbutton|label)\s+("(?:\\.|[^"\\\n])*")')


class _Stub:
    """Pickle içindeki her Ren'Py nesnesinin yerini tutan etkisiz nesne."""

    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls)
        self.__dict__["_args"] = args
        return self

    def __init__(self, *args, **kwargs):
        pass

    def __setstate__(self, state):
        parts = state if isinstance(state, tuple) and len(state) == 2 else (state,)
        rest = []
        for part in parts:
            if isinstance(part, dict):
                self.__dict__.update({str(key): value for key, value in part.items()})
            elif part is not None:
                rest.append(part)
        if rest:
            self.__dict__["_state"] = rest

    def append(self, value):
        self.__dict__.setdefault("_items", []).append(value)

    def extend(self, values):
        self.__dict__.setdefault("_items", []).extend(values)

    def __setitem__(self, key, value):
        self.__dict__.setdefault("_items", []).append((key, value))


class _Expr(str):
    def __new__(cls, text="", *args):
        return str.__new__(cls, text)

    def __setstate__(self, state):
        pass


class SafeUnpickler(pickle.Unpickler):
    _stubs: Dict[str, type] = {}
    _plain = {
        "RevertableList": list, "RevertableDict": dict, "RevertableSet": set, "RobustDict": dict,
        "OrderedDict": dict, "set": set, "frozenset": frozenset, "PyExpr": _Expr,
    }

    def find_class(self, module: str, name: str) -> Any:
        if name in self._plain:
            return self._plain[name]
        if name == "bytes":
            return bytes
        if (module, name) == ("_codecs", "encode"):
            return lambda text, encoding="latin-1": text.encode(encoding)  # protokol 2 bayt dizileri
        if name == "defaultdict":
            return lambda *args: {}
        if name == "_reconstructor":
            return lambda cls, base, state: cls(state) if cls is _Expr else cls.__new__(cls)
        return self._stubs.setdefault(name, type(name.rsplit(".", 1)[-1], (_Stub,), {}))


def safe_loads(data: bytes) -> Any:
    return SafeUnpickler(io.BytesIO(data), encoding="utf-8", errors="replace").load()


def read_rpyc(data: bytes) -> Any:
    header = b"RENPY RPC2"
    if data.startswith(header):
        position = len(header)
        while True:
            slot, start, length = struct.unpack_from("<III", data, position)
            if slot == 1:
                return safe_loads(zlib.decompress(data[start:start + length]))
            if slot == 0:
                raise ValueError("rpyc içinde betik yok")
            position += 12
    return safe_loads(zlib.decompress(data))


def read_rpa(path: Path) -> Iterator[Tuple[str, bytes]]:
    """Arşivdeki betik dosyalarını döndürür."""
    with open(path, "rb") as fh:
        first = fh.readline(200).split()
        if not first or first[0] not in (b"RPA-3.0", b"RPA-2.0"):
            raise ValueError("bilinmeyen .rpa sürümü")
        offset = int(first[1], 16)
        key = 0
        if first[0] == b"RPA-3.0":
            for part in first[2:]:
                key ^= int(part, 16)
        fh.seek(offset)
        index = pickle_index(zlib.decompress(fh.read()))
        for name, parts in index.items():
            if not name.endswith((".rpyc", ".rpy")):
                continue
            chunks = []
            for part in parts:
                prefix = part[2] if len(part) > 2 else b""
                if isinstance(prefix, str):
                    prefix = prefix.encode("latin-1")
                fh.seek(part[0] ^ key)
                chunks.append(prefix + fh.read((part[1] ^ key) - len(prefix)))
            yield name.replace("\\", "/"), b"".join(chunks)


def pickle_index(data: bytes) -> Dict[str, list]:
    index = SafeUnpickler(io.BytesIO(data), encoding="latin-1").load()
    if not isinstance(index, dict):
        raise ValueError(".rpa dizini okunamadı")
    return index


def _literal(text: str) -> str:
    try:
        value = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError):
        return ""
    return value if isinstance(value, str) else ""


def collect(tree: Any, dialogue: Set[str], strings: Set[str]) -> None:
    """Söz dizimi ağacından konuşmaları ve arayüz metinlerini toplar."""
    stack, seen = [tree], set()
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            if "_(" in node:
                strings.update(filter(None, (_literal(m) for m in _MARKED.findall(node))))
            continue
        if isinstance(node, (int, float, bytes, type(None), type)) or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, (list, tuple, set, frozenset)):
            stack.extend(node)
        elif isinstance(node, _Stub):
            fields = node.__dict__
            kind = type(node).__name__
            if fields.get("language") and kind.startswith("Translate"):
                continue  # oyunun başka dildeki çevirisi
            if kind in ("Say", "TranslateSay") and isinstance(fields.get("what"), str):
                dialogue.add(str(fields["what"]))
            elif kind == "Menu":
                for item in fields.get("items") or ():
                    if isinstance(item, tuple) and item and isinstance(item[0], str):
                        dialogue.add(str(item[0]))
            elif kind == "SLDisplayable":
                shown = getattr(fields.get("displayable"), "__name__", "").lower()
                if "text" in shown or "label" in shown:
                    for value in fields.get("positional") or ():
                        match = _ONLY_LITERAL.fullmatch(value) if isinstance(value, str) else None
                        text = _literal(match.group(1)) if match else ""
                        if text and not _FILE_LIKE.match(text):
                            strings.add(text)
            stack.extend(fields.values())


def collect_source(text: str, dialogue: Set[str], strings: Set[str]) -> None:
    """Derlenmiş hâli olmayan .rpy dosyaları için satır satır okuma."""
    strings.update(filter(None, (_literal(m) for m in _MARKED.findall(text))))
    in_label = False
    for line in text.splitlines():
        if line and not line[0].isspace():
            in_label = line.startswith("label ")
        shown = _RPY_SCREEN.match(line)
        if shown and not in_label:
            strings.add(_literal(shown.group(1)))
        elif in_label:
            match = _RPY_CHOICE.match(line) or _RPY_SAY.match(line)
            if match:
                dialogue.add(re.sub(r"[ \n]+", " ", _literal(match.group(1))))


def quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


RUNTIME = '''\ufeff# LPA Türkçe yaması tarafından eklendi. Silinince oyun eski diline döner.
init 999 python:
    import json as _lpa_json

    config.language = "%(lang)s"
    _lpa_file = renpy.file("zzz_lpa_tr.json")
    _lpa_dialogue = _lpa_json.loads(_lpa_file.read().decode("utf-8"))
    _lpa_file.close()
    _lpa_previous_filter = config.say_menu_text_filter

    def _lpa_filter(what):
        if _preferences.language == "%(lang)s":
            what = _lpa_dialogue.get(what, what)
        if _lpa_previous_filter is not None:
            what = _lpa_previous_filter(what)
        return what

    config.say_menu_text_filter = _lpa_filter
''' % {"lang": LANGUAGE}


class RenpyAdapter(Adapter):
    engine = "Ren'Py"

    @classmethod
    def matches(cls, root: Path) -> bool:
        game = root / "game"
        if not game.is_dir():
            return False
        if (root / "renpy").is_dir():
            return True
        return any(next(game.glob(pattern), None) for pattern in ("*.rpa", "*.rpyc", "*.rpy"))

    def _scripts(self, emit) -> Iterator[Tuple[str, bytes]]:
        game = self.root / "game"
        for archive in sorted(game.rglob("*.rpa")):
            try:
                yield from read_rpa(archive)
            except (ValueError, KeyError, TypeError, struct.error, zlib.error, pickle.UnpicklingError) as exc:
                emit("log", text=f"{archive.name} okunamadı, atlandı ({exc})")
        for base in (game, self.root / "renpy" / "common"):
            for path in sorted(base.rglob("*.rpy*")):
                if path.suffix in (".rpyc", ".rpy"):
                    yield path.relative_to(base).as_posix(), path.read_bytes()

    def run(self, translator, install: Install, emit) -> int:
        dialogue: Set[str] = set()
        strings: Set[str] = set()
        sources: Dict[str, bytes] = {}
        compiled = set()
        failed: List[str] = []
        for name, data in self._scripts(emit):
            if name.startswith("tl/"):
                continue
            if name.endswith(".rpy"):
                sources[name] = data
                continue
            try:
                collect(read_rpyc(data), dialogue, strings)
                compiled.add(name[:-1])
            except Exception as exc:  # noqa: BLE001 - tek bozuk betik diğerlerini durdurmasın
                failed.append(name)
                emit("log", text=f"{name} okunamadı ({type(exc).__name__})")
        for name, data in sources.items():
            if name not in compiled:
                collect_source(data.decode("utf-8-sig", "replace"), dialogue, strings)
        dialogue.discard("")
        strings.discard("")
        if not dialogue and not strings:
            raise GameError("Oyunun betikleri okunamadı (şifrelenmiş ya da korunmuş olabilir).")
        table = translate_with_progress(translator, sorted(dialogue) + sorted(strings), emit, brackets=True)

        lines = [f"\ufefftranslate {LANGUAGE} strings:", ""]
        for text in sorted(strings):
            if table.get(text, text) != text:
                lines += [f"    old {quote(text)}", f"    new {quote(table[text])}", ""]
        output = {
            "game/zzz_lpa_tr.json": json.dumps(
                {text: table[text] for text in sorted(dialogue) if text in table}, ensure_ascii=False
            ).encode("utf-8"),
            "game/zzz_lpa_tr.rpy": RUNTIME.encode("utf-8"),
        }
        if len(lines) > 2:
            output[f"game/tl/{LANGUAGE}/strings.rpy"] = "\n".join(lines).encode("utf-8")
        emit("stage", text="Türkçe dosyalar oyuna kuruluyor")
        install.write_many(output)
        install.mark_generated(["game/zzz_lpa_tr.rpyc", f"game/tl/{LANGUAGE}/strings.rpyc"])
        return len(table)
