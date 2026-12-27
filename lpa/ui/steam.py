"""Salt-okunur Steam kurulum tespiti.

Oyun kimliği veya klasör adı sabit kodlanmaz: Steam kütüphaneleri ve
appmanifest dosyaları taranır, adaylar kullanıcıya sunulur. Hiçbir yazma
işlemi yapılmaz.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

DEFAULT_STEAM_PATHS = (
    r"C:\Program Files (x86)\Steam",
    r"C:\Program Files\Steam",
)

_VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"')
_PAK_SKIP_DIRS = {
    "binaries", "intermediate", "saved", "deriveddatacache",
    "logs", ".git", "__pycache__",
}
_EXE_SKIP_DIRS = {
    "intermediate", "saved", "deriveddatacache", "logs",
    ".git", "__pycache__",
}

_CACHE: Dict[str, Any] = {"time": 0.0, "games": []}


def vdf_unescape(value: str) -> str:
    return value.replace("\\\\", "\\").replace('\\"', '"')


def parse_library_paths(text: str) -> List[str]:
    """libraryfolders.vdf içindeki kütüphane yollarını döndürür."""
    return [vdf_unescape(match) for match in _VDF_PATH_RE.findall(text)]


def _acf_value(text: str, key: str) -> str:
    match = re.search(r'"' + re.escape(key) + r'"\s+"([^"]*)"', text)
    return vdf_unescape(match.group(1)) if match else ""


def parse_appmanifest_text(text: str, appid: str) -> Optional[Dict[str, str]]:
    name = _acf_value(text, "name")
    install_dir = _acf_value(text, "installdir")
    if not name or not install_dir:
        return None
    return {"appid": str(appid), "name": name, "installdir": install_dir}


def steam_root() -> Optional[Path]:
    if os.name == "nt":
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                value, _ = winreg.QueryValueEx(key, "SteamPath")
                if value:
                    path = Path(str(value))
                    if path.is_dir():
                        return path
        except OSError:
            pass
    for raw in DEFAULT_STEAM_PATHS:
        path = Path(raw)
        if path.is_dir():
            return path
    return None


def library_roots(steam: Optional[Path] = None) -> List[Path]:
    root = steam or steam_root()
    if root is None:
        return []
    vdf = root / "steamapps" / "libraryfolders.vdf"
    roots: List[Path] = []
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        for raw in parse_library_paths(text):
            candidate = Path(raw)
            if (candidate / "steamapps").is_dir() and candidate not in roots:
                roots.append(candidate)
    if root not in roots:
        roots.insert(0, root)
    return roots


def installed_games(library_roots_input: Optional[Sequence[Path]] = None) -> List[Dict[str, str]]:
    roots = list(library_roots_input) if library_roots_input is not None else library_roots()
    games: List[Dict[str, str]] = []
    seen: set[str] = set()
    for library in roots:
        steamapps = library / "steamapps"
        if not steamapps.is_dir():
            continue
        for manifest in sorted(steamapps.glob("appmanifest_*.acf")):
            appid = manifest.stem.removeprefix("appmanifest_")
            try:
                text = manifest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            data = parse_appmanifest_text(text, appid)
            if not data or appid in seen:
                continue
            game_root = steamapps / "common" / data["installdir"]
            if not game_root.is_dir():
                continue
            seen.add(appid)
            games.append({
                **data,
                "game_root": str(game_root),
                "library": str(library),
            })
    games.sort(key=lambda game: game["name"].casefold())
    return games


def installed_games_cached(ttl_seconds: float = 60.0) -> List[Dict[str, str]]:
    now = time.time()
    if now - float(_CACHE["time"]) < ttl_seconds and _CACHE["games"]:
        return list(_CACHE["games"])
    games = installed_games()
    _CACHE["time"] = now
    _CACHE["games"] = games
    return list(games)


def clear_games_cache() -> None:
    _CACHE["time"] = 0.0
    _CACHE["games"] = []


def _walk(root: Path, skip: set[str], max_depth: int = 5):
    for dirpath, dirnames, filenames in os.walk(root):
        try:
            depth = len(Path(dirpath).relative_to(root).parts)
        except ValueError:
            dirnames[:] = []
            continue
        if depth >= max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = [name for name in dirnames if name.lower() not in skip]
        yield Path(dirpath), dirnames, filenames


def _file_info(path: Path, name: str) -> Dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "name": name,
        "size": stat.st_size,
        "modified": time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)
        ),
    }


def find_pak_candidates(game_root: Path, limit: int = 50) -> List[Dict[str, Any]]:
    root = Path(game_root)
    if not root.is_dir():
        return []
    found: List[Dict[str, Any]] = []
    for directory, dirnames, filenames in _walk(root, _PAK_SKIP_DIRS):
        if directory.name.lower() != "paks":
            continue
        for name in filenames:
            if name.lower().endswith(".pak"):
                found.append(_file_info(directory / name, name))
        dirnames[:] = []
    found.sort(key=lambda row: (
        0 if row["name"].lower().endswith("-windowsnoeditor.pak") else 1,
        -row["size"],
        row["name"].casefold(),
    ))
    return found[:limit]


def find_exe_candidates(game_root: Path, limit: int = 30) -> List[Dict[str, Any]]:
    root = Path(game_root)
    if not root.is_dir():
        return []
    found: List[Dict[str, Any]] = []
    for directory, _dirnames, filenames in _walk(root, _EXE_SKIP_DIRS):
        parts = {part.lower() for part in directory.parts}
        in_bin_win = "binaries" in parts and "win64" in parts
        for name in filenames:
            lowered = name.lower()
            if not lowered.endswith(".exe"):
                continue
            if in_bin_win or "win64-shipping" in lowered:
                found.append(_file_info(directory / name, name))
    found.sort(key=lambda row: (
        0 if "win64-shipping" in row["name"].lower() else 1,
        row["name"].casefold(),
    ))
    return found[:limit]


def cover_path(appid: str) -> Optional[Path]:
    """Steam'in diskte sakladığı kapak görseli; ağdan indirme yapılmaz."""
    root = steam_root()
    if root is None:
        return None
    cache = root / "appcache" / "librarycache"
    flat = cache / f"{appid}_library_600x900.jpg"
    if flat.is_file():
        return flat
    return next((cache / appid).rglob("library_600x900.jpg"), None)


def epic_games() -> List[Dict[str, str]]:
    """Epic Games Launcher'ın kurulum kayıtları."""
    folder = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    games = []
    for item in sorted(folder.glob("*.item")) if folder.is_dir() else ():
        try:
            data = json.loads(item.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        root = data.get("InstallLocation")
        if root and Path(root).is_dir():
            games.append({
                "appid": "", "name": data.get("DisplayName") or Path(root).name,
                "installdir": Path(root).name, "game_root": root, "library": "Epic Games",
            })
    return games
