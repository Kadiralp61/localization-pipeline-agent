"""Unity: BepInEx + XUnity.AutoTranslator kurar ve Türkçeye ayarlar.

Unity metinleri tek bir dosyada durmaz; bu yüzden oyun açıkken ekrana gelen her
yazı (menü, diyalog, altyazı) çevrilir ve sonraki açılışlar için saklanır.
İndirilen paketler sabit SHA-256 değerleriyle doğrulanır.
"""

from __future__ import annotations

import hashlib
import io
import re
import struct
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, Optional

from ..glossary import TERMS
from .base import Adapter, GameError, Install

_BEPINEX = "https://github.com/BepInEx/BepInEx/releases/download/"
_XUNITY = "https://github.com/bbepis/XUnity.AutoTranslator/releases/download/"
PACKAGES = {
    "mono-x64": (
        _BEPINEX + "v5.4.23.5/BepInEx_win_x64_5.4.23.5.zip",
        "82f9878551030f54657792c0740d9d51a09500eeae1fba21106b0c441e6732c4",
    ),
    "mono-x86": (
        _BEPINEX + "v5.4.23.5/BepInEx_win_x86_5.4.23.5.zip",
        "37651c79e40d6f909572a4f461ac25350bb3ef8fe7fbd29f1aa8791a33b84c82",
    ),
    "il2cpp-x64": (
        _BEPINEX + "v6.0.0-pre.2/BepInEx-Unity.IL2CPP-win-x64-6.0.0-pre.2.zip",
        "616ec7eb06cf11b2a0000e8fcef04d1b12bb58e84a2e0bdac9523234fc193ceb",
    ),
    "il2cpp-x86": (
        _BEPINEX + "v6.0.0-pre.2/BepInEx-Unity.IL2CPP-win-x86-6.0.0-pre.2.zip",
        "cfef3a1e946dac5db8b9de4de1a922f47584dd775da32863f36762fbaad80f19",
    ),
    "translator-mono": (
        _XUNITY + "v5.6.1/XUnity.AutoTranslator-BepInEx-5.6.1.zip",
        "fbb7d1bbe2c7cc168da6dccbc500fb74786a85a548f52495c8a1592ac46407f5",
    ),
    "translator-il2cpp": (
        _XUNITY + "v5.6.1/XUnity.AutoTranslator-BepInEx-IL2CPP-5.6.1.zip",
        "9d6b26e9d4957459bdb64b6d4852edb39cd5e8d31c28e0a157cefd6510ada811",
    ),
    "fonts": (
        _XUNITY + "v5.3.0/TMP_Font_AssetBundles.zip",
        "cd18628ea3bd1128fa172b910ae15685f89ff689b20c4836d42d42491c26dd39",
    ),
}
CACHE = Path(__file__).resolve().parents[2] / "work" / "indirilenler"
CONFIG = "BepInEx/config/AutoTranslatorConfig.ini"


def fetch(name: str, emit) -> bytes:
    url, expected = PACKAGES[name]
    target = CACHE / url.rsplit("/", 1)[1]
    if target.is_file():
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() == expected:
            return data
    emit("stage", text=f"{target.name} indiriliyor")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "LPA"}), timeout=60) as response:
            data = response.read()
    except OSError as exc:
        raise GameError(f"{target.name} indirilemedi. İnternet bağlantını kontrol et. ({exc})") from exc
    if hashlib.sha256(data).hexdigest() != expected:
        raise GameError(f"{target.name} doğrulanamadı; güvenlik için kurulmadı.")
    CACHE.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return data


def unzip(data: bytes) -> Dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {info.filename: archive.read(info) for info in archive.infolist() if not info.is_dir()}


def exe_bits(path: Path) -> str:
    with open(path, "rb") as fh:
        head = fh.read(4096)
    offset = struct.unpack_from("<I", head, 0x3C)[0]
    if head[:2] != b"MZ" or head[offset:offset + 4] != b"PE\0\0":
        raise GameError(f"{path.name} geçerli bir Windows programı değil.")
    return {0x8664: "x64", 0x14C: "x86"}.get(struct.unpack_from("<H", head, offset + 4)[0], "")


class UnityAdapter(Adapter):
    engine = "Unity"

    @staticmethod
    def _data_dir(root: Path) -> Optional[Path]:
        for path in sorted(root.glob("*_Data")):
            if any((path / name).exists() for name in ("globalgamemanagers", "data.unity3d", "mainData")):
                return path
        return None

    @classmethod
    def matches(cls, root: Path) -> bool:
        return cls._data_dir(root) is not None

    @property
    def il2cpp(self) -> bool:
        return (self.root / "GameAssembly.dll").is_file()

    def note(self) -> str:
        text = (
            "Yazılar oyun açıkken çevrilir: yeni bir yazı ilk kez çıktığında bir iki saniye orijinal dilde "
            "görünebilir. Oynarken internet açık olmalı."
        )
        if self.il2cpp:
            text += " Bu oyun için destek deneyseldir ve ilk açılış birkaç dakika sürebilir."
        return text

    def _unity_year(self) -> int:
        data = self._data_dir(self.root)
        for name in ("globalgamemanagers", "data.unity3d", "mainData"):
            if (data / name).is_file():
                with open(data / name, "rb") as fh:
                    match = re.search(rb"(\d{1,4})\.\d+\.\d+[abfp]\d+", fh.read(4096))
                if match:
                    return int(match.group(1))
        return 0

    def run(self, translator, install: Install, emit) -> int:
        data_dir = self._data_dir(self.root)
        exe = self.root / (data_dir.name[: -len("_Data")] + ".exe")
        if not exe.is_file():
            raise GameError(f"{exe.name} bulunamadı. Yalnızca oyunların Windows sürümü destekleniyor.")
        bits = exe_bits(exe)
        if not bits:
            raise GameError("Bu oyunun işlemci mimarisi desteklenmiyor.")
        kind = "il2cpp" if self.il2cpp else "mono"
        output: Dict[str, bytes] = {}
        has_loader = (self.root / "BepInEx" / "core").is_dir()
        if has_loader:
            emit("log", text="Oyunda zaten BepInEx var; yalnızca çeviri eklentisi ekleniyor")
        elif (self.root / "winhttp.dll").exists():
            raise GameError("Oyun klasöründe başka bir mod yükleyici var (winhttp.dll). Önce onu kaldır.")
        else:
            output.update(unzip(fetch(f"{kind}-{bits}", emit)))
        output.update(unzip(fetch(f"translator-{kind}", emit)))

        year = self._unity_year()
        font = ""
        if year >= 2018:
            font = "arialuni_sdf_u2018" if year == 2018 else "arialuni_sdf_u2019"
            output[font] = unzip(fetch("fonts", emit))[font]
        if (self.root / CONFIG).is_file():
            emit("log", text="Var olan çeviri eklentisi ayarları yedeklendi")
        output[CONFIG] = self._config(translator, font).encode("utf-8")
        output["BepInEx/Translation/tr/Text/lpa_terimler.txt"] = self._terms().encode("utf-8")
        emit("stage", text="Çeviri eklentisi oyuna kuruluyor")
        install.write_many(output)
        generated = ["BepInEx/Translation/tr/Text/_AutoGeneratedTranslations.txt"]
        generated += [f"BepInEx/Translation/tr/Text/{name}.txt" for name in ("_Substitutions", "_Preprocessors", "_Postprocessors")]
        if not has_loader:
            generated += ["BepInEx/config/BepInEx.cfg", "BepInEx/LogOutput.log", "BepInEx/cache"]
            if kind == "il2cpp":
                generated += ["BepInEx/interop", "BepInEx/unity-libs", "BepInEx/ErrorLog.log"]
        install.mark_generated(generated)
        return 0

    @staticmethod
    def _terms() -> str:
        rows = []
        for source, target in TERMS.items():
            for shown in dict.fromkeys((source.capitalize(), source.title())):
                rows.append(f"{shown}={target}")
        return "\n".join(dict.fromkeys(rows)) + "\n"

    @staticmethod
    def _config(translator, font: str) -> str:
        google = translator.backend.name == "google"
        lines = [
            "[Service]", "Endpoint=" + ("GoogleTranslateV2" if google else "CustomTranslate"),
            "FallbackEndpoint=" + ("GoogleTranslate" if google else ""), "",
            "[General]", "Language=tr", "FromLanguage=auto", "",
            "[TextFrameworks]", "EnableUGUI=True", "EnableUIElements=True", "EnableNGUI=True",
            "EnableTextMeshPro=True", "EnableTextMesh=True", "EnableIMGUI=False", "",
            "[Behaviour]", "MaxCharactersPerTranslation=400", "EnableUIResizing=True",
            "HandleRichText=True", f"FallbackFontTextMeshPro={font}",
        ]
        if translator.simplify:
            lines.append("TranslationPostProcessing=ReplaceMacronWithCircumflex;ReplaceHtmlEntities;RemoveAllDiacritics")
        if not google:
            lines += ["", "[Custom]", "Url=http://127.0.0.1:8765/api/oyun-ici"]
        return "\n".join(lines) + "\n"
