"""Tek komutla Türkçeleştirme: oyunu tanır, çevirir, kurar; istenirse geri alır.

    python -m lpa.auto incele        --oyun <klasör>
    python -m lpa.auto turkcelestir  --oyun <klasör> [--ceviri google|groq|ollama] [--sade]
    python -m lpa.auto geri-al       --oyun <klasör>

Arayüz ilerlemeyi ``@@{json}`` satırlarından okur.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from .games import GameError, SubtitleAdapter, inspect_game, pick_adapter
from .games.base import Install
from .mt import PROVIDERS, Translator
from .translate import TranslationError

MEMORY = Path(__file__).resolve().parents[1] / "work" / "ceviri_bellegi.sqlite"


def emit(kind: str, **data) -> None:
    print("@@" + json.dumps({"kind": kind, **data}, ensure_ascii=False), flush=True)


def translate_game(root: Path, translator: Translator, emit=emit) -> int:
    info = inspect_game(root)
    if not info["supported"]:
        raise GameError(info["reason"])
    emit("engine", name=info["engine"], note=info["note"])
    if Install.exists(root):
        # Kaynak her zaman orijinal metindir; eski yamanın üstüne çevrilmez.
        emit("stage", text="Önceki Türkçe yama kaldırılıyor")
        Install(root).restore()
    adapter = pick_adapter(root)
    install = Install(root)
    emit("stage", text="Oyunun metinleri okunuyor")
    try:
        count = adapter.run(translator, install, emit)
        if not isinstance(adapter, SubtitleAdapter) and SubtitleAdapter.matches(root):
            emit("stage", text="Ara sahne altyazıları çevriliyor")
            count += SubtitleAdapter(root).run(translator, install, emit)
    except BaseException:
        if Install.exists(root):
            Install(root).restore()
        raise
    if not Install.exists(root):
        raise GameError("Bu oyunda çevrilecek metin bulunamadı.")
    emit("done", count=count, note=info["note"])
    return count


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(prog="lpa.auto", description="Oyunu Türkçeleştir")
    parser.add_argument("islem", choices=("incele", "turkcelestir", "geri-al"))
    parser.add_argument("--oyun", required=True)
    parser.add_argument("--ceviri", choices=PROVIDERS, default="google")
    parser.add_argument("--sade", action="store_true", help="ğ, ş, ı harflerini g, s, i yapar")
    args = parser.parse_args(argv)
    root = Path(args.oyun)
    try:
        if not root.is_dir():
            raise GameError(f"Klasör bulunamadı: {root}")
        if args.islem == "incele":
            print(json.dumps(inspect_game(root), ensure_ascii=False, indent=2))
        elif args.islem == "geri-al":
            if not Install.exists(root):
                raise GameError("Bu oyunda kurulu bir Türkçe yama yok.")
            skipped = Install(root).restore()
            emit("restored", skipped=len(skipped))
        else:
            translate_game(root, Translator(args.ceviri, MEMORY, simplify=args.sade))
    except (GameError, TranslationError) as exc:
        emit("error", text=str(exc))
        return 1
    except PermissionError as exc:
        emit("error", text=f"Dosyaya yazılamadı. Oyun açıksa kapatıp yeniden dene. ({exc.filename})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
