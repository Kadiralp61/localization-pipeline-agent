"""Bağdaştırıcıların ortak parçaları: geri alınabilir kurulum ve ilerleme bildirimi."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List

STATE_DIR = "_turkce_yama"

ANTICHEAT = {
    "easyanticheat": "Easy Anti-Cheat",
    "easyanticheat_eos": "Easy Anti-Cheat",
    "start_protected_game.exe": "Easy Anti-Cheat",
    "battleye": "BattlEye",
    "equ8": "EQU8",
    "gameguard": "nProtect GameGuard",
    "xigncode": "XIGNCODE3",
}


class GameError(RuntimeError):
    """Kullanıcıya olduğu gibi gösterilebilecek hata."""


def find_anticheat(root: Path) -> str:
    level = [root]
    for _ in range(4):
        following = []
        for directory in level:
            try:
                children = list(directory.iterdir())
            except OSError:
                continue
            for child in children:
                name = ANTICHEAT.get(child.name.lower())
                if name:
                    return name
                if child.is_dir():
                    following.append(child)
        level = following[:400]
    return ""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class Install:
    """Oyun klasörüne yapılan her yazmayı kaydeder ve geri alabilir.

    Kayıt, dosyaya dokunmadan önce diske yazılır; iş yarıda kesilse bile
    ``restore`` oyunu eski hâline getirir.
    """

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.state = self.root / STATE_DIR
        self.manifest = self.state / "kayit.json"
        self.files: Dict[str, Dict[str, Any]] = {}
        self.generated: List[str] = []
        if self.manifest.is_file():
            data = json.loads(self.manifest.read_text(encoding="utf-8"))
            self.files = data["files"]
            self.generated = data["generated"]

    @staticmethod
    def exists(root: Path) -> bool:
        return (Path(root) / STATE_DIR / "kayit.json").is_file()

    def _target(self, relative: str) -> Path:
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root) or target == self.root:
            raise GameError(f"Oyun klasörü dışına yazılamaz: {relative}")
        return target

    def _save(self) -> None:
        self.state.mkdir(parents=True, exist_ok=True)
        temporary = self.manifest.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"files": self.files, "generated": self.generated}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        os.replace(temporary, self.manifest)

    def write_many(self, items: Dict[str, bytes]) -> None:
        """Önce tüm yedekleri ve kaydı, sonra dosyaları yazar."""
        for relative, data in items.items():
            relative = Path(relative).as_posix()
            target = self._target(relative)
            entry = self.files.get(relative)
            if entry is None:
                entry = {"backup": None}
                if target.is_file():
                    backup = f"yedek/{len(self.files):05d}{target.suffix}"
                    destination = self.state / backup
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, destination)
                    entry = {"backup": backup, "original": sha256(destination)}
                self.files[relative] = entry
            entry["installed"] = hashlib.sha256(data).hexdigest()
        self._save()
        for relative, data in items.items():
            target = self._target(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".lpa-tmp")
            temporary.write_bytes(data)
            os.replace(temporary, target)

    def mark_generated(self, paths: Iterable[str]) -> None:
        """Oyun çalışınca yamanın oluşturacağı dosyalar; geri alırken silinir."""
        self.generated = sorted(set(self.generated) | set(paths))
        self._save()

    def restore(self) -> List[str]:
        skipped = []
        parents = set()
        for relative, entry in self.files.items():
            target = self._target(relative)
            parents.add(target.parent)
            if entry["backup"] is None:
                target.unlink(missing_ok=True)
                continue
            current = sha256(target) if target.is_file() else None
            if current is not None and current not in (entry["installed"], entry["original"]):
                # Oyun güncellenmiş: yeni dosya zaten orijinaldir, ezme.
                skipped.append(relative)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.state / entry["backup"], target)
            if sha256(target) != entry["original"]:
                raise GameError(f"Yedek geri yüklenemedi: {relative}")
        for relative in self.generated:
            target = self._target(relative)
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
            parents.add(target.parent)
        for directory in sorted(parents, key=lambda p: -len(p.parts)):
            while directory != self.root and directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
                directory = directory.parent
        shutil.rmtree(self.state)
        return skipped


Emit = Callable[..., None]


class Adapter:
    engine = ""

    def __init__(self, root: Path):
        self.root = Path(root)

    @classmethod
    def matches(cls, root: Path) -> bool:
        raise NotImplementedError

    def note(self) -> str:
        """Oyuncunun kurulumdan sonra bilmesi gereken tek cümle."""
        return ""

    def run(self, translator, install: Install, emit: Emit) -> int:
        """Çeviriyi kurar ve çevrilen metin sayısını döndürür."""
        raise NotImplementedError


def translate_with_progress(translator, texts, emit: Emit, brackets: bool = False) -> Dict[str, str]:
    texts = list(texts)
    result = translator.translate(
        texts, lambda done, total, pair=None: emit("progress", done=done, total=total, pair=pair), brackets
    )
    emit("language", code=translator.lang)
    samples = [
        [source, target] for source, target in result.items()
        if 12 <= len(source) <= 140 and "\n" not in source and source != target
    ]
    step = max(1, len(samples) // 12)
    emit("samples", rows=samples[::step][:12])
    return result
