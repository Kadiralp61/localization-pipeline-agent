"""Oyun motoru bağdaştırıcıları ve otomatik tanıma."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import Adapter, GameError, find_anticheat
from .renpy import RenpyAdapter
from .rpgmaker import RpgMakerAdapter
from .subtitles import SubtitleAdapter
from .unity import UnityAdapter
from .unreal import UnrealAdapter

ADAPTERS = (UnrealAdapter, UnityAdapter, RenpyAdapter, RpgMakerAdapter)


def pick_adapter(root: Path) -> Optional[Adapter]:
    for adapter in ADAPTERS:
        if adapter.matches(root):
            return adapter(root)
    if SubtitleAdapter.matches(root):
        return SubtitleAdapter(root)
    return None


def _unsupported_engine(root: Path) -> str:
    names: List[str] = [p.name.lower() for p in root.iterdir()]
    if any(name.endswith(".pck") for name in names):
        return "Godot"
    if "data.win" in names:
        return "GameMaker"
    if any(name.endswith((".rgssad", ".rgss2a", ".rgss3a")) for name in names):
        return "RPG Maker XP/VX"
    if any((child / "gameinfo.txt").is_file() for child in root.iterdir() if child.is_dir()):
        return "Source"
    return ""


def inspect_game(root: Path) -> Dict[str, Any]:
    """Oyunu değiştirmeden motorunu ve durumunu bildirir."""
    from .base import Install

    root = Path(root)
    info: Dict[str, Any] = {
        "path": str(root), "name": root.name, "engine": "", "supported": False,
        "installed": Install.exists(root), "reason": "", "note": "",
    }
    adapter = pick_adapter(root)
    if adapter is None:
        engine = _unsupported_engine(root)
        info["engine"] = engine
        info["reason"] = (
            f"{engine} oyunları henüz desteklenmiyor." if engine
            else "Oyunun motoru tanınamadı. Oyunun .exe dosyasının bulunduğu ana klasörü seçtiğinden emin ol."
        )
        return info
    info["engine"] = adapter.engine
    info["note"] = adapter.note()
    cheat = find_anticheat(root)
    if cheat:
        info["reason"] = (
            f"Bu oyunda {cheat} hile koruması var. Oyun dosyalarına yama eklemek hesabının "
            "yasaklanmasına yol açabileceği için bu oyun çevrilmiyor."
        )
        return info
    info["supported"] = True
    return info


__all__ = ["Adapter", "GameError", "inspect_game", "pick_adapter", "SubtitleAdapter"]
