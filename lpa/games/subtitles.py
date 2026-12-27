"""Oyun klasöründe açık duran altyazı dosyaları: .srt, .vtt, .ass, .ssa."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Tuple

from .base import STATE_DIR, Adapter, Install, translate_with_progress

EXTENSIONS = (".srt", ".vtt", ".ass", ".ssa")
_LANGUAGE = re.compile(
    r"(?:^|[\\/_.\- ])(en|eng|english|en-us|en_us|en-gb|ar|cs|de|deu|ger|german|es|esp|spanish|fr|fra|french|it|ita|"
    r"italian|ja|jp|jpn|japanese|ko|kor|korean|pl|pol|polish|pt|pt-br|ptbr|ru|rus|russian|tr|tur|turkish|uk|zh|zh-cn|"
    r"zh-tw|chs|cht|chinese)(?=$|[\\/_.\- ])",
    re.IGNORECASE,
)
_ENGLISH = {"en", "eng", "english", "en-us", "en_us", "en-gb"}
_TIME = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?[.,]\d{2,3}\s*-->")


def find_subtitles(root: Path) -> List[Path]:
    found = []
    for directory, folders, names in os.walk(root):
        folders[:] = [name for name in folders if name != STATE_DIR]
        found.extend(Path(directory) / name for name in names if name.lower().endswith(EXTENSIONS))
    tagged = {}
    for path in found:
        match = _LANGUAGE.findall(str(path.relative_to(root).with_suffix("")))
        tagged[path] = match[-1].lower() if match else ""
    if any(tag in _ENGLISH for tag in tagged.values()):
        # Birden çok dil varsa yalnızca İngilizce olanlar Türkçeleşir.
        found = [path for path in found if tagged[path] in _ENGLISH or not tagged[path]]
    return sorted(found)


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def rewrite(text: str, kind: str, tr: Callable[[str], str]) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    out: List[str] = []
    if kind in (".ass", ".ssa"):
        for line in lines:
            if line.startswith("Dialogue:"):
                parts = line.split(",", 9)
                if len(parts) == 10:
                    body = parts[9].replace("\\N", "\n").replace("\\h", " ")
                    parts[9] = tr(body).replace("\n", "\\N")
                    line = ",".join(parts)
            out.append(line)
        return newline.join(out)
    position = 0
    while position < len(lines):
        out.append(lines[position])
        if _TIME.search(lines[position]):
            cue = []
            while position + 1 < len(lines) and lines[position + 1].strip():
                position += 1
                cue.append(lines[position])
            if cue:
                out.extend(tr("\n".join(cue)).split("\n"))
        position += 1
    return newline.join(out)


class SubtitleAdapter(Adapter):
    engine = "Altyazı dosyaları"

    @classmethod
    def matches(cls, root: Path) -> bool:
        return bool(find_subtitles(root))

    def note(self) -> str:
        return "Yalnızca klasördeki altyazı dosyaları çevrilebilir; oyunun menüleri değişmez."

    def run(self, translator, install: Install, emit) -> int:
        files: Dict[Path, Tuple[str, bool]] = {}
        for path in find_subtitles(self.root):
            data = path.read_bytes()
            files[path] = (decode(data), data[:2] in (b"\xff\xfe", b"\xfe\xff"))
        texts: List[str] = []
        for path, (text, _) in files.items():
            rewrite(text, path.suffix.lower(), lambda value: texts.append(value) or value)
        if not texts:
            return 0
        table = translate_with_progress(translator, texts, emit)
        output = {}
        for path, (text, wide) in files.items():
            changed = rewrite(text, path.suffix.lower(), lambda value: table.get(value, value))
            if changed != text:
                output[path.relative_to(self.root).as_posix()] = changed.encode("utf-16" if wide else "utf-8-sig")
        install.write_many(output)
        return len(table)
