"""RPG Maker MV/MZ: ``data/*.json`` içindeki diyalog, seçenek ve terimler."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .base import Adapter, GameError, Install, translate_with_progress

_CODE = re.compile(r"\\[A-Za-z]+\[[^\]]*\]|\\.")
_DATABASE = {
    "Actors.json": ("name", "nickname", "profile"),
    "Armors.json": ("name", "description"),
    "Classes.json": ("name",),
    "Enemies.json": ("name",),
    "Items.json": ("name", "description"),
    "Skills.json": ("name", "description", "message1", "message2"),
    "States.json": ("name", "message1", "message2", "message3", "message4"),
    "Weapons.json": ("name", "description"),
}
_SYSTEM_LISTS = ("armorTypes", "elements", "equipTypes", "skillTypes", "weaponTypes")
_ENGINE_LABELS = (
    "Always Dash", "Command Remember", "Touch UI", "BGM Volume", "BGS Volume", "ME Volume", "SE Volume",
)
_ENGINE_TR = {
    "Always Dash": "Hep Koş", "Command Remember": "Komutu Hatırla", "Touch UI": "Dokunmatik Arayüz",
    "BGM Volume": "Müzik Sesi", "BGS Volume": "Ortam Sesi", "ME Volume": "Ezgi Sesi", "SE Volume": "Efekt Sesi",
}


def _visible(line: str) -> int:
    return len(_CODE.sub("", line))


def wrap_dialogue(text: str, width: int) -> List[str]:
    """Kontrol kodlarını saymadan satırlara böler."""
    codes: List[str] = []

    def hide(match: re.Match) -> str:
        codes.append(match.group(0))
        return chr(0xE000 + len(codes) - 1)

    hidden = _CODE.sub(hide, text)
    lines, current, used = [], "", 0
    for word in hidden.split():
        size = sum(not 0xE000 <= ord(ch) < 0xF8FF for ch in word)
        if current and used + 1 + size > width:
            lines.append(current)
            current, used = word, size
        else:
            used += size + (1 if current else 0)
            current = f"{current} {word}" if current else word
    lines.append(current)
    return ["".join(codes[ord(c) - 0xE000] if 0xE000 <= ord(c) < 0xE000 + len(codes) else c for c in line) for line in lines]


class RpgMakerAdapter(Adapter):
    engine = "RPG Maker MV/MZ"

    @staticmethod
    def _base(root: Path) -> Optional[Path]:
        for base in (root / "www", root):
            if (base / "data" / "System.json").is_file() and (base / "js").is_dir():
                return base
        return None

    @classmethod
    def matches(cls, root: Path) -> bool:
        return cls._base(root) is not None

    def run(self, translator, install: Install, emit) -> int:
        base = self._base(self.root)
        documents: Dict[Path, object] = {}
        for path in sorted((base / "data").glob("*.json")):
            try:
                documents[path] = json.loads(path.read_text(encoding="utf-8-sig"))
            except (ValueError, UnicodeDecodeError):
                if path.name == "System.json":
                    raise GameError("Oyunun veri dosyaları şifreli; bu oyun çevrilemiyor.")
        texts: List[str] = []
        self._walk(documents, lambda text: texts.append(text) or text)
        table = translate_with_progress(translator, texts, emit)
        before = {path: json.dumps(doc, ensure_ascii=False) for path, doc in documents.items()}
        self._walk(documents, lambda text: table.get(text, text))

        output: Dict[str, bytes] = {}
        for path, doc in documents.items():
            after = json.dumps(doc, ensure_ascii=False)
            if after != before[path]:
                packed = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
                output[path.relative_to(self.root).as_posix()] = packed.encode("utf-8")
        for name in ("rpg_windows.js", "rmmz_windows.js"):
            script = base / "js" / name
            if script.is_file():
                source = script.read_bytes().decode("utf-8")
                changed = source
                for label in _ENGINE_LABELS:
                    changed = re.sub(
                        r"(addCommand\(\s*(['\"]))" + label + r"(\2)",
                        lambda m, value=_ENGINE_TR[label]: m.group(1) + value + m.group(3),
                        changed,
                    )
                if changed != source:
                    output[script.relative_to(self.root).as_posix()] = changed.encode("utf-8")
        emit("stage", text="Türkçe dosyalar oyuna kuruluyor")
        install.write_many(output)
        return len(table)

    def _walk(self, documents: Dict[Path, object], tr: Callable[[str], str]) -> None:
        for path, doc in documents.items():
            fields = _DATABASE.get(path.name)
            if fields and isinstance(doc, list):
                for row in doc:
                    for field in fields:
                        if isinstance(row, dict) and row.get(field):
                            row[field] = tr(row[field])
            elif path.name == "System.json" and isinstance(doc, dict):
                self._system(doc, tr)
            elif path.name == "CommonEvents.json" and isinstance(doc, list):
                for event in doc:
                    if event:
                        event["list"] = self._commands(event["list"], tr)
            elif path.name == "Troops.json" and isinstance(doc, list):
                for troop in doc:
                    for page in (troop or {}).get("pages", ()):
                        page["list"] = self._commands(page["list"], tr)
            elif re.fullmatch(r"Map\d+\.json", path.name) and isinstance(doc, dict):
                if doc.get("displayName"):
                    doc["displayName"] = tr(doc["displayName"])
                for event in doc.get("events", ()):
                    for page in (event or {}).get("pages", ()):
                        page["list"] = self._commands(page["list"], tr)

    @staticmethod
    def _system(doc: dict, tr) -> None:
        for name in _SYSTEM_LISTS:
            if isinstance(doc.get(name), list):
                doc[name] = [tr(value) if value else value for value in doc[name]]
        terms = doc.get("terms", {})
        for name in ("basic", "commands", "params"):
            if isinstance(terms.get(name), list):
                terms[name] = [tr(value) if value else value for value in terms[name]]
        messages = terms.get("messages")
        if isinstance(messages, dict):
            for key, value in messages.items():
                if value:
                    messages[key] = tr(value)

    @staticmethod
    def _commands(commands: List[dict], tr) -> List[dict]:
        out: List[dict] = []
        position = 0
        while position < len(commands):
            command = commands[position]
            code, params = command.get("code"), command.get("parameters", [])
            if code in (401, 405):
                # Art arda gelen satırlar tek cümledir; birlikte çevrilip yeniden bölünür.
                group = [command]
                while position + len(group) < len(commands) and commands[position + len(group)].get("code") == code:
                    group.append(commands[position + len(group)])
                lines = [str(row["parameters"][0]) for row in group]
                joined = " ".join(line.strip() for line in lines if line.strip())
                translated = tr(joined) if joined else joined
                if translated == joined:
                    out.extend(group)
                else:
                    # Uzayan metin ek satır olur; oyun 4 satırdan sonrasını yeni kutuda gösterir.
                    width = max(38, min(54, max(map(_visible, lines))))
                    for line in wrap_dialogue(translated, width):
                        out.append({**command, "parameters": [line]})
                position += len(group)
                continue
            if code == 101 and len(params) > 4 and params[4]:
                command = {**command, "parameters": [*params[:4], tr(params[4]), *params[5:]]}
            elif code == 102 and params and isinstance(params[0], list):
                command = {**command, "parameters": [[tr(c) if c else c for c in params[0]], *params[1:]]}
            elif code == 402 and len(params) > 1 and params[1]:
                command = {**command, "parameters": [params[0], tr(params[1]), *params[2:]]}
            elif code in (320, 324, 325) and len(params) > 1 and params[1]:
                command = {**command, "parameters": [params[0], tr(params[1]), *params[2:]]}
            out.append(command)
            position += 1
        return out
