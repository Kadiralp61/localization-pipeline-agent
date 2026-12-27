"""Yerel web paneli.

Tarayıcı yalnızca bu dosyada tanımlı sabit komut şablonlarını tetikler; keyfi
komut gönderemez. ``.env`` sunucu tarafında okunur ve alt süreçlere ortam
değişkeni olarak geçer; API anahtarı hiçbir HTTP yanıtına yazılmaz. Pak okuma
(child process) dışında pyuepak kullanılmaz, böylece ağ bloğu uzun çeviriyi
etkilemez.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from ..games import inspect_game
from ..games.base import Install
from ..mt import PROVIDERS, Translator
from ..translate import TranslationError, load_dotenv
from .steam import (
    clear_games_cache,
    cover_path,
    epic_games,
    find_exe_candidates,
    find_pak_candidates,
    installed_games_cached,
    steam_root,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).resolve().parent / "static"
WORK_DIR = REPO_ROOT / "work" / "ui"
WORK_DIR.mkdir(parents=True, exist_ok=True)

# Sunucu sürecinde yüklenir; alt süreçler ortamı miras alır. Değer asla
# serialize edilmez, yalnızca var/yok bilgisi /api/config ile döner.
load_dotenv(str(REPO_ROOT / ".env"))

ALLOWED_TEXT_FILES = {
    "strings.jsonl",
    "tr.jsonl",
    "tr.resolved.jsonl",
    "resolve.log",
}
MAX_TEXT_BYTES = 2_000_000
APPROVE_TOKEN = "APPROVE"

_SECRET_PATTERNS = (
    re.compile(r"gsk_[A-Za-z0-9_\-]{6,}", re.IGNORECASE),
    re.compile(r"(GROQ_API_KEY\s*=\s*)[^\s,;'\"}]+", re.IGNORECASE),
)
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class BusyError(RuntimeError):
    """Zaten çalışan bir iş varken yeni iş başlatıldı."""


def redact(text: str) -> str:
    """Loglarda olası API anahtarlarını maskeler."""

    def _mask(match: re.Match) -> str:
        if match.lastindex:
            return match.group(1) + "[REDACTED]"
        return "[REDACTED]"

    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(_mask, text)
    return text


def _safe_token(value: Any, label: str, default: str) -> str:
    value = str(value or default)
    if not _TOKEN_RE.fullmatch(value):
        raise ValueError(f"{label} geçersiz: {value}")
    return value


def _require_file(value: Any, label: str) -> Path:
    path = Path(str(value or "")).expanduser()
    if not path.is_file():
        raise ValueError(f"{label} bulunamadı: {path}")
    return path


def _require_dir(value: Any, label: str) -> Path:
    path = Path(str(value or "")).expanduser()
    if not path.is_dir():
        raise ValueError(f"{label} bulunamadı: {path}")
    return path


def _safe_text_path(name: Any) -> Path:
    name = str(name or "")
    if name not in ALLOWED_TEXT_FILES:
        raise ValueError("Bu dosya arayüz tarafından düzenlenemez")
    return WORK_DIR / name


def _require_approval(payload: Dict[str, Any]) -> None:
    if payload.get("approved") is not True or payload.get("confirm") != APPROVE_TOKEN:
        raise ValueError("Onay reddedildi: onay kutusu ve APPROVE yazısı zorunlu.")


def _resolve_game_root(payload: Dict[str, Any]) -> Path:
    appid = str(payload.get("appid") or "")
    if appid:
        for game in installed_games_cached():
            if game["appid"] == appid:
                return _require_dir(game["game_root"], "Steam oyun klasörü")
        raise ValueError("Seçilen Steam oyunu bulunamadı; listeyi yenileyin.")
    if payload.get("game_root"):
        return _require_dir(payload["game_root"], "oyun klasörü")
    raise ValueError("Önce bir Steam oyunu seçin veya oyun klasörünü girin.")


def _rollback_target(dest_dir: Any) -> Path:
    base = _require_dir(dest_dir, "oyun Paks dizini")
    mods = base / "~mods"
    if not mods.is_dir():
        raise ValueError("~mods dizini yok; geri alınacak override pak bulunamadı.")
    target = mods / "ZZZ_LPA_TR_P.pak"
    if target.resolve().parent.name != "~mods":
        raise ValueError("Geri alma hedefi ~mods dışında kalamaz.")
    return target


def do_rollback(dest_dir: Any) -> List[str]:
    target = _rollback_target(dest_dir)
    backup = Path(str(target) + ".bak")
    lines: List[str] = []
    if target.exists():
        target.unlink()
        lines.append("Override pak silindi: " + str(target))
    else:
        lines.append("Override pak zaten yok: " + str(target))
    if backup.is_file():
        shutil.copy2(backup, target)
        lines.append("Yedek geri kopyalandı: " + str(backup))
    elif target.exists():
        lines.append("Yedek bulunamadı; yeni pak korundu.")
    return lines


def _cli(*args: str) -> List[str]:
    return [sys.executable, "-m", "lpa.cli", *args]


def build_commands(kind: str, payload: Dict[str, Any]) -> List[List[str]]:
    """Yalnızca bilinen iş türleri için sabit argv listeleri üretir."""

    if kind == "inspect":
        pak = _require_file(payload.get("pak"), "pak dosyası")
        locale = _safe_token(payload.get("locale"), "locale", "en")
        name = _safe_token(payload.get("name"), "locres adı", "Game.locres")
        cmd = _cli(
            "inspect",
            "--pak", str(pak),
            "--locale", locale,
            "--name", name,
        )
        if payload.get("reference_locale"):
            ref = _safe_token(payload.get("reference_locale"), "referans locale", "")
            cmd += ["--reference-locale", ref]
        cmd += ["--out", str(WORK_DIR / "strings.jsonl")]
        return [cmd]

    if kind == "translate":
        provider = str(payload.get("provider") or "groq")
        if provider not in ("groq", "ollama"):
            raise ValueError("provider yalnızca groq veya ollama olabilir")
        return [_cli(
            "translate",
            "--input", str(WORK_DIR / "strings.jsonl"),
            "--out", str(WORK_DIR / "tr.jsonl"),
            "--provider", provider,
        )]

    if kind == "resolve":
        return [_cli(
            "resolve",
            "--input", str(WORK_DIR / "tr.jsonl"),
            "--out", str(WORK_DIR / "tr.resolved.jsonl"),
            "--log", str(WORK_DIR / "resolve.log"),
        )]

    if kind == "build_verify":
        pak = _require_file(payload.get("pak"), "pak dosyası")
        internal = str(payload.get("internal_path") or "")
        if not internal or ".." in internal or not internal.endswith(".locres"):
            raise ValueError("Önce geçerli bir pak içi locres yolu bulunmalı.")
        expected = WORK_DIR / "expected.locres"
        out_pak = WORK_DIR / "ZZZ_LPA_TR_P.pak"
        extract = [
            sys.executable,
            str(REPO_ROOT / "tests" / "extract_expected.py"),
            str(pak), internal, str(expected),
        ]
        build = _cli(
            "build",
            "--input", str(WORK_DIR / "tr.resolved.jsonl"),
            "--source-pak", str(pak),
            "--out-pak", str(out_pak),
        )
        verify = _cli(
            "verify",
            "--pak", str(out_pak),
            "--internal-path", internal,
            "--expected-locres", str(expected),
        )
        return [extract, build, verify]

    if kind in ("apply", "launch"):
        _require_approval(payload)
        if kind == "apply":
            pak = _require_file(payload.get("pak") or str(WORK_DIR / "ZZZ_LPA_TR_P.pak"), "override pak")
            dest = _require_dir(payload.get("dest_dir"), "Paks dizini")
            return [_cli("apply", "--pak", str(pak), "--dest-dir", str(dest), "--approve")]
        exe = _require_file(payload.get("exe"), "oyun çalıştırılabilir dosyası")
        return [_cli("launch", "--exe", str(exe), "--approve")]

    if kind in ("turkcelestir", "geri-al"):
        root = _require_dir(payload.get("path"), "Oyun klasörü")
        cmd = [sys.executable, "-m", "lpa.auto", kind, "--oyun", str(root)]
        if kind == "turkcelestir":
            provider = str(payload.get("provider") or "google")
            if provider not in PROVIDERS:
                raise ValueError("Çeviri seçeneği geçersiz.")
            cmd += ["--ceviri", provider]
            if payload.get("simplify") is True:
                cmd.append("--sade")
        return [cmd]

    raise ValueError(f"bilinmeyen iş türü: {kind}")


def locate_internal_path(pak: Any, locale: Any = "en", name: Any = "Game.locres") -> str:
    """Pak içindeki locres yolunu ayrı süreçte bulur (ağ bloğu izole kalır)."""
    pak_path = _require_file(pak, "pak dosyası")
    loc = _safe_token(locale, "locale", "en")
    locname = _safe_token(name, "locres adı", "Game.locres")
    code = (
        "import sys; from lpa.pak import PyUePakAdapter; "
        "print(PyUePakAdapter(sys.argv[1]).find_locres(sys.argv[2], sys.argv[3]))"
    )
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run(
        [sys.executable, "-c", code, str(pak_path), loc, locname],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    if proc.returncode != 0:
        detail = redact((proc.stderr or proc.stdout or "locres yolu bulunamadı").strip())
        raise ValueError(detail)
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Pak içinde locres yolu bulunamadı.")
    return lines[-1]


@dataclass
class Job:
    id: str
    kind: str
    commands: List[List[str]] = field(default_factory=list)
    status: str = "queued"
    returncode: Optional[int] = None
    error: str = ""
    lines: "deque[str]" = field(default_factory=lambda: deque(maxlen=800))
    proc: Optional[subprocess.Popen] = None
    started: float = field(default_factory=time.time)
    finished: Optional[float] = None


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: Optional[Job] = None
        self._history: "deque[Job]" = deque(maxlen=30)

    def start(self, kind: str, commands: List[List[str]]) -> str:
        if not commands:
            raise ValueError("Çalıştırılacak komut yok")
        with self._lock:
            if self._current and self._current.status == "running":
                raise BusyError("Zaten çalışan bir iş var; önce bitmesini bekleyin.")
            job = Job(id=uuid.uuid4().hex[:10], kind=kind, commands=commands)
            self._current = job
            self._history.appendleft(job)
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job.id

    def _run(self, job: Job) -> None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        with self._lock:
            job.status = "running"
        try:
            for cmd in job.commands:
                with self._lock:
                    if job.status == "canceled":
                        break
                    job.lines.append("$ " + " ".join(f'"{p}"' if " " in p else p for p in cmd))
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(REPO_ROOT),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
                with self._lock:
                    job.proc = proc
                assert proc.stdout is not None
                try:
                    for line in proc.stdout:
                        with self._lock:
                            job.lines.append(redact(line.rstrip("\r\n")))
                finally:
                    proc.stdout.close()
                code = proc.wait()
                with self._lock:
                    job.returncode = code
                    job.proc = None
                    if job.status == "canceled":
                        break
                if code != 0:
                    with self._lock:
                        job.status = "failed"
                        job.lines.append(f"[HATA] komut {code} ile bitti")
                    break
            else:
                with self._lock:
                    job.status = "done"
        except Exception as exc:  # noqa: BLE001 - kullanıcıya güvenli mesaj döner
            with self._lock:
                job.status = "failed"
                job.error = redact(str(exc))
                job.lines.append("[HATA] " + job.error)
        finally:
            with self._lock:
                job.finished = time.time()

    def cancel(self) -> bool:
        with self._lock:
            job = self._current
            if not job or job.status not in ("queued", "running"):
                return False
            proc = job.proc
            job.status = "canceled"
            job.finished = time.time()
            job.lines.append("[IPTAL] iş kullanıcı tarafından durduruldu")
        if proc is not None and proc.poll() is None:
            proc.terminate()
            if job.kind == "turkcelestir":
                self._undo_partial(job, proc)
        return True

    @staticmethod
    def _undo_partial(job: Job, proc: subprocess.Popen) -> None:
        """Yarıda kesilen kurulumu geri alır; çeviri belleği korunur."""
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        command = job.commands[0]
        root = Path(command[command.index("--oyun") + 1])
        if Install.exists(root):
            Install(root).restore()

    def clear(self) -> None:
        with self._lock:
            if self._current and self._current.status == "running":
                raise BusyError("Çalışan iş temizlenemez.")
            self._current = None

    @staticmethod
    def _summary(job: Job) -> Dict[str, Any]:
        return {
            "id": job.id,
            "kind": job.kind,
            "path": (
                job.commands[0][job.commands[0].index("--oyun") + 1]
                if job.commands and "--oyun" in job.commands[0] else ""
            ),
            "status": job.status,
            "returncode": job.returncode,
            "error": job.error,
            "lines": list(job.lines),
            "started": job.started,
            "finished": job.finished,
        }

    def current(self) -> Dict[str, Any]:
        with self._lock:
            if not self._current:
                return {"status": "idle", "lines": []}
            return self._summary(self._current)

    def history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [self._summary(job) for job in list(self._history)[:10]]


manager = JobManager()
app = FastAPI(title="LPA Yerel Çeviri Paneli", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


ALLOWED_HOSTS = {"127.0.0.1", "localhost", "testserver"}


@app.middleware("http")
async def security_headers(request, call_next):  # type: ignore[no-untyped-def]
    # Panel oyun klasörlerine yazabildiği için başka sitelerden gelen istekler reddedilir.
    host = request.headers.get("host", "").rsplit(":", 1)[0]
    origin = request.headers.get("origin")
    foreign = origin is not None and origin.split("://", 1)[-1] != request.headers.get("host")
    if host not in ALLOWED_HOSTS or foreign or request.headers.get("sec-fetch-site") == "cross-site":
        return PlainTextResponse("Bu istek kabul edilmiyor.", status_code=403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/gelismis")
def advanced() -> FileResponse:
    return FileResponse(STATIC_DIR / "gelismis.html")


@app.get("/api/oyunlar")
def list_games(refresh: int = 0) -> List[Dict[str, Any]]:
    if refresh:
        clear_games_cache()
    return [
        {
            "name": game["name"],
            "path": game["game_root"],
            "cover": game["appid"] if game["appid"] and cover_path(game["appid"]) else "",
            "installed": Install.exists(Path(game["game_root"])),
        }
        for game in [*installed_games_cached(), *epic_games()]
    ]


@app.get("/api/kapak/{appid}")
def game_cover(appid: str) -> FileResponse:
    path = cover_path(appid) if appid.isdigit() else None
    if path is None:
        raise HTTPException(status_code=404, detail="Kapak yok")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/incele")
def inspect_path(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        return inspect_game(_require_dir(payload.get("path"), "Oyun klasörü"))
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc


_PICKER = (
    "import tkinter as tk; from tkinter import filedialog as f; r=tk.Tk(); r.withdraw(); "
    "r.attributes('-topmost', True); print(f.askdirectory(title='Oyunun klasörünü seç'))"
)


@app.post("/api/klasor-sec")
def choose_folder() -> Dict[str, str]:
    """Tarayıcı tam yolu veremediği için Windows'un klasör penceresini açar."""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _PICKER], capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=600,
        )
    except subprocess.TimeoutExpired:
        return {"path": ""}
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail="Klasör penceresi açılamadı; yolu elle yapıştır.")
    return {"path": proc.stdout.strip()}


_live_lock = threading.Lock()
_live: Optional[Translator] = None


@app.get("/api/oyun-ici")
def translate_live(text: str) -> PlainTextResponse:
    """Unity eklentisi, Groq/Ollama seçildiğinde metinleri buradan çevirtir."""
    global _live
    if len(text) > 2000:
        raise HTTPException(status_code=413, detail="Metin çok uzun")
    try:
        with _live_lock:
            if _live is None:
                provider = "groq" if os.environ.get("GROQ_API_KEY") else "ollama"
                _live = Translator(provider, REPO_ROOT / "work" / "ceviri_bellegi.sqlite")
            result = _live.translate([text]).get(text, text)
    except TranslationError as exc:
        raise HTTPException(status_code=503, detail=redact(str(exc))) from exc
    return PlainTextResponse(result)


@app.get("/api/config")
def config() -> Dict[str, Any]:
    groq_ready = bool(os.environ.get("GROQ_API_KEY"))
    return {
        "repo": str(REPO_ROOT),
        "work_dir": str(WORK_DIR),
        "groq_ready": groq_ready,
        "default_provider": "groq" if groq_ready else "ollama",
        "ollama_model": "qwen2.5:7b-instruct-q4_K_M",
        "defaults": {
            "locale": "en",
            "name": "Game.locres",
            "reference_locale": "tr",
        },
    }


@app.post("/api/jobs")
def start_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    kind = str(payload.get("kind") or "")
    try:
        commands = build_commands(kind, payload)
        job_id = manager.start(kind, commands)
    except BusyError as exc:
        raise HTTPException(status_code=409, detail=redact(str(exc))) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc
    return {"id": job_id, "status": "queued"}


@app.get("/api/jobs/current")
def current_job() -> Dict[str, Any]:
    return manager.current()


@app.get("/api/jobs/history")
def job_history() -> List[Dict[str, Any]]:
    return manager.history()


@app.post("/api/jobs/cancel")
def cancel_job() -> Dict[str, bool]:
    return {"ok": manager.cancel()}


@app.post("/api/jobs/clear")
def clear_job() -> Dict[str, bool]:
    try:
        manager.clear()
    except BusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True}


@app.get("/api/detect/steam/games")
def detect_steam_games(refresh: int = 0) -> Dict[str, Any]:
    if refresh:
        clear_games_cache()
    root = steam_root()
    return {
        "steam_root": str(root) if root else None,
        "games": installed_games_cached(),
    }


@app.post("/api/detect/steam/paks")
def detect_steam_paks(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        root = _resolve_game_root(payload)
        return {"candidates": find_pak_candidates(root)}
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc


@app.post("/api/detect/steam/exe")
def detect_steam_exe(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        root = _resolve_game_root(payload)
        return {"candidates": find_exe_candidates(root)}
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc


@app.post("/api/locate")
def locate(payload: Dict[str, Any]) -> Dict[str, str]:
    try:
        path = locate_internal_path(
            payload.get("pak"),
            payload.get("locale", "en"),
            payload.get("name", "Game.locres"),
        )
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc
    return {"internal_path": path}


@app.post("/api/rollback")
def rollback(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        _require_approval(payload)
        lines = do_rollback(payload.get("dest_dir"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=redact(str(exc))) from exc
    return {"ok": True, "lines": [redact(line) for line in lines]}


@app.get("/api/text")
def read_text(name: str) -> PlainTextResponse:
    try:
        path = _safe_text_path(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    content = path.read_text(encoding="utf-8") if path.is_file() else ""
    return PlainTextResponse(content, media_type="text/plain; charset=utf-8")


@app.post("/api/text")
def write_text(payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        path = _safe_text_path(payload.get("name"))
        content = str(payload.get("content") or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if len(content.encode("utf-8")) > MAX_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="Dosya çok büyük")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return {"ok": True, "name": path.name}


@app.get("/api/files")
def list_files() -> List[Dict[str, Any]]:
    rows = []
    for path in sorted(WORK_DIR.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        stat = path.stat()
        rows.append({
            "name": path.name,
            "size": stat.st_size,
            "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
        })
    return rows
