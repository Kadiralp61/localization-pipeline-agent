"""Build a minimal override .pak containing only the modified .locres."""

from __future__ import annotations

import os
from typing import Optional

from .pak import _install_oodle_stub, no_network


class PackageError(RuntimeError):
    pass


def build_override_pak(
    internal_path: str,
    locres_bytes: bytes,
    output_path: str,
    version_name: str = "V10",
) -> str:
    """Create an override pak at ``output_path`` with one file inside.

    ``version_name`` is pyuepak's enum name; V10 corresponds to the raw pak
    version 11 used by the pilot game.
    """
    _install_oodle_stub()
    try:
        from pyuepak import PakFile, PakVersion
    except ImportError as exc:
        raise PackageError("pyuepak kurulu değil") from exc

    try:
        version = PakVersion[version_name]
    except KeyError as exc:
        raise PackageError(f"bilinmeyen pak sürümü: {version_name}") from exc

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    pak = PakFile()
    pak.set_version(version)
    pak.add_file(internal_path, locres_bytes)
    with no_network():
        pak.write(output_path)

    verify_pak(output_path, internal_path, locres_bytes)
    return output_path


def verify_pak(pak_path: str, internal_path: str, expected: bytes) -> None:
    """Read the generated pak back and byte-compare its single entry."""
    from .pak import PyUePakAdapter

    adapter = PyUePakAdapter(pak_path)
    files = adapter.list_files()
    if files != [internal_path]:
        raise PackageError(f"beklenmeyen pak içeriği: {files}")
    actual = adapter.read_file(internal_path)
    if actual != expected:
        raise PackageError("pak içindeki locres beklenen byte'larla eşleşmiyor")
