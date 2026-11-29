"""Command line interface. Apply and launch require an explicit --approve flag."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from typing import Optional

from .locres import parse_locres, serialize_locres
from .package import build_override_pak
from .pak import PyUePakAdapter
from .reference import apply_reference, build_reference_map
from .resolve import resolve_shared_slots
from .scope import apply_scope
from .strings import extract_strings, read_jsonl, write_jsonl
from .translate import (
    DEFAULT_GROQ_MODEL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_TEMPERATURE,
    GroqProvider,
    OllamaProvider,
    ProviderConfig,
    translate_records,
)
from .validate import validate_binary, validate_records


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lpa", description="Unreal localization pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="pak'tan locres oku, kapsamı filtrele, JSONL üret")
    inspect.add_argument("--pak", required=True)
    inspect.add_argument("--locale", default="en")
    inspect.add_argument("--name", default="Game.locres")
    inspect.add_argument("--reference-locale")
    inspect.add_argument("--out", required=True)

    translate = sub.add_parser("translate", help="JSONL içindeki eksik çevirileri doldur")
    translate.add_argument("--input", required=True)
    translate.add_argument("--out", required=True)
    translate.add_argument("--provider", choices=("groq", "ollama"), default="groq")
    translate.add_argument("--model")
    translate.add_argument("--batch-size", type=int, default=40)

    resolve = sub.add_parser("resolve", help="paylaşımlı slot çakışmalarını çoğunlukla çöz")
    resolve.add_argument("--input", required=True)
    resolve.add_argument("--out", required=True)
    resolve.add_argument("--log", required=True)
    resolve.add_argument("--policy", choices=("majority",), default="majority")

    build = sub.add_parser("build", help="çevirileri doğrula ve override _P.pak oluştur")
    build.add_argument("--input", required=True)
    build.add_argument("--source-pak", required=True)
    build.add_argument("--locale", default="en")
    build.add_argument("--name", default="Game.locres")
    build.add_argument("--out-pak", required=True)
    build.add_argument("--pak-version", default="V10")

    apply_cmd = sub.add_parser("apply", help="override pak'ı ~mods klasörüne kopyala")
    apply_cmd.add_argument("--pak", required=True)
    apply_cmd.add_argument("--dest-dir", required=True)
    apply_cmd.add_argument("--approve", action="store_true", help="açık onay gerektirir")

    launch = sub.add_parser("launch", help="oyunu başlat")
    launch.add_argument("--exe", required=True)
    launch.add_argument("--approve", action="store_true", help="açık onay gerektirir")
    launch.add_argument("--args", nargs="*", default=[])

    verify = sub.add_parser("verify", help="override pak'ı doğrula")
    verify.add_argument("--pak", required=True)
    verify.add_argument("--internal-path", required=True)
    verify.add_argument("--expected-locres")
    return parser


def _cmd_inspect(args) -> int:
    pak = PyUePakAdapter(args.pak)
    path = pak.find_locres(args.locale, args.name)
    locres = parse_locres(pak.read_file(path))
    scope = apply_scope(extract_strings(locres))
    print(scope.report())
    if args.reference_locale:
        ref_path = pak.find_locres(args.reference_locale, args.name)
        ref_locres = parse_locres(pak.read_file(ref_path))
        result = apply_reference(scope.included, build_reference_map(ref_locres))
        print(result.report())
    count = write_jsonl(scope.included, args.out)
    print(f"JSONL: {args.out} ({count} kayıt)")
    return 0


def _cmd_translate(args) -> int:
    if os.path.isfile(args.out):
        rows = read_jsonl(args.out)
        print(f"Kaldığın yerden devam ediliyor: {args.out}")
    else:
        rows = read_jsonl(args.input)

    if args.provider == "groq":
        provider = GroqProvider(ProviderConfig(model=args.model or DEFAULT_GROQ_MODEL))
        interval = 30.0  # hesabın output-token/dakika limiti için güvenli tempo
    else:
        provider = OllamaProvider(
            ProviderConfig(
                model=args.model or DEFAULT_OLLAMA_MODEL,
                temperature=DEFAULT_OLLAMA_TEMPERATURE,
            )
        )
        interval = 0.0

    def checkpoint(current_rows, _filled) -> None:
        write_jsonl_from_dicts(current_rows, args.out)

    filled = translate_records(
        rows,
        provider,
        args.batch_size,
        notice=lambda msg: print(msg, file=sys.stderr),
        min_interval=interval,
        on_progress=checkpoint,
    )
    write_jsonl_from_dicts(rows, args.out)
    print(f"{filled} çeviri eklendi -> {args.out}")
    return 0


def write_jsonl_from_dicts(rows, path: str) -> None:
    import json

    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _cmd_resolve(args) -> int:
    rows = read_jsonl(args.input)
    report = resolve_shared_slots(rows, args.policy)
    write_jsonl_from_dicts(rows, args.out)
    log_dir = os.path.dirname(os.path.abspath(args.log))
    os.makedirs(log_dir, exist_ok=True)
    with open(args.log, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(report.lines) + "\n")
    print(f"{report.report()} -> {args.out}")
    print(f"Karar logu -> {args.log}")
    return 0


def _cmd_build(args) -> int:
    rows = read_jsonl(args.input)
    report = validate_records(rows)
    print(report.report())
    if not report.ok:
        return 1

    pak = PyUePakAdapter(args.source_pak)
    internal_path = pak.find_locres(args.locale, args.name)
    original_bytes = pak.read_file(internal_path)
    original = parse_locres(original_bytes)
    working = parse_locres(original_bytes)

    changed = {}
    for row in rows:
        index = row["string_index"]
        if index not in changed:
            changed[index] = original.string_table[index].text.value
        working.string_table[index].text.set_value(row["translation"])

    output = serialize_locres(working)
    binary_report = validate_binary(original_bytes, output, changed)
    print(binary_report.report())
    if not binary_report.ok:
        return 1

    build_override_pak(internal_path, output, args.out_pak, args.pak_version)
    print(f"Override pak: {args.out_pak} ({os.path.getsize(args.out_pak)} byte)")
    return 0


def _cmd_apply(args) -> int:
    if not args.approve:
        print("REDDİLDİ: apply için --approve onayı gerekiyor.")
        return 2
    dest_dir = os.path.join(args.dest_dir, "~mods")
    os.makedirs(dest_dir, exist_ok=True)
    target = os.path.join(dest_dir, "ZZZ_LPA_TR_P.pak")
    if os.path.exists(target):
        backup = target + ".bak"
        shutil.copy2(target, backup)
        print(f"Önceki override yedeklendi: {backup}")
    shutil.copy2(args.pak, target)
    print(f"Uygulandı: {target}")
    print("Geri alma: ilgili .pak dosyasını ~mods içinden silin.")
    return 0


def _cmd_launch(args) -> int:
    if not args.approve:
        print("REDDİLDİ: launch için --approve onayı gerekiyor.")
        return 2
    if not os.path.isfile(args.exe):
        print(f"Çalıştırılabilir bulunamadı: {args.exe}")
        return 1
    print(f"Başlatılıyor: {args.exe}")
    subprocess.Popen([args.exe, *args.args], cwd=os.path.dirname(args.exe))
    return 0


def _cmd_verify(args) -> int:
    from .package import verify_pak

    expected = None
    if args.expected_locres:
        with open(args.expected_locres, "rb") as fh:
            expected = fh.read()
    if expected is None:
        adapter = PyUePakAdapter(args.pak)
        print("Pak girdileri:", adapter.list_files())
        return 0
    verify_pak(args.pak, args.internal_path, expected)
    print("Doğrulama GEÇTİ")
    return 0


def main(argv: Optional[list] = None) -> int:
    args = _parser().parse_args(argv)
    commands = {
        "inspect": _cmd_inspect,
        "translate": _cmd_translate,
        "resolve": _cmd_resolve,
        "build": _cmd_build,
        "apply": _cmd_apply,
        "launch": _cmd_launch,
        "verify": _cmd_verify,
    }
    return commands[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
