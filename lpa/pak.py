"""Pak reader adapter.

pyuepak is used as an isolated, read-only adapter. Two guards are installed
before it is imported:

  * Oodle is replaced by a stub, so no DLL is ever downloaded or loaded.
  * Network calls are blocked only while the pak is being read, then restored
    so a local Ollama provider can still be used in the same process.
"""

from __future__ import annotations

import socket
import sys
import types
import urllib.request
from contextlib import contextmanager
from typing import List


class PakError(RuntimeError):
    pass


class _NoOodle:
    def decompress(self, *args, **kwargs):
        raise PakError("Oodle sıkıştırması bu çalıştırmada devre dışı")

    def compress(self, *args, **kwargs):
        raise PakError("Oodle sıkıştırması bu çalıştırmada devre dışı")


def _install_oodle_stub() -> None:
    if "pyuepak.oodle" in sys.modules:
        return
    stub = types.ModuleType("pyuepak.oodle")
    stub.oodle = lambda: _NoOodle()
    stub.OodleError = PakError
    stub.HashMismatch = PakError
    stub.InitializationFailed = PakError
    sys.modules["pyuepak.oodle"] = stub


@contextmanager
def no_network():
    """Block outbound network for the duration of the block, then restore."""
    original_urlopen = urllib.request.urlopen
    original_connect = socket.socket.connect

    def blocked(*args, **kwargs):
        raise PakError("ağ erişimi pak okuma sırasında devre dışı")

    urllib.request.urlopen = blocked
    socket.socket.connect = blocked
    try:
        yield
    finally:
        urllib.request.urlopen = original_urlopen
        socket.socket.connect = original_connect


class PyUePakAdapter:
    def __init__(self, pak_path: str):
        self.pak_path = pak_path
        self._pak = None
        _install_oodle_stub()
        try:
            from pyuepak import PakFile
        except ImportError as exc:
            raise PakError(
                "pyuepak kurulu değil; izole venv'de 'pip install pyuepak' gerekir"
            ) from exc
        with no_network():
            self._pak = PakFile()
            self._pak.read(pak_path)

    def list_files(self) -> List[str]:
        return list(self._pak.list_files())

    def read_file(self, path: str) -> bytes:
        with no_network():
            return self._pak.read_file(path)

    def find_locres(self, locale: str, name: str = "Game.locres") -> str:
        suffix = f"/{locale}/{name}"
        matches = [path for path in self.list_files() if path.endswith(suffix)]
        if not matches:
            raise PakError(f"pak içinde {suffix} bulunamadı")
        return sorted(matches)[0]

    def find_locmeta(self, name: str = "Game.locmeta") -> str:
        matches = [path for path in self.list_files() if path.endswith("/" + name)]
        if not matches:
            raise PakError(f"pak içinde {name} bulunamadı")
        return sorted(matches)[0]
