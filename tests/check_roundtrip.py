"""Local development check against extracted pilot fixtures (not committed)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.locres import parse_locres, serialize_locres  # noqa: E402

FIXTURES = os.environ.get(
    "LPA_FIXTURES",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"),
)


def check(name: str) -> None:
    path = os.path.join(FIXTURES, name)
    with open(path, "rb") as fh:
        data = fh.read()
    locres = parse_locres(data)
    rebuilt = serialize_locres(locres)
    print(f"{name}: version={locres.version} namespaces={len(locres.namespaces)} "
          f"entries={locres.entry_count} header_count={locres.header_entry_count} "
          f"table={len(locres.string_table)} trailer={len(locres.trailer)}")
    print(f"  namespace names: {[ns.name_text for ns in locres.namespaces]}")
    print(f"  roundtrip identical: {rebuilt == data} "
          f"({len(rebuilt)} vs {len(data)} bytes)")
    if rebuilt != data:
        first = next((i for i, (a, b) in enumerate(zip(rebuilt, data)) if a != b), None)
        print(f"  first diff at: {first}")
        raise SystemExit(1)
    for ns in locres.namespaces[:1]:
        for entry in ns.entries[:3]:
            text = locres.string_table[entry.string_index].text.value
            print(f"  sample key={entry.key_text[:48]!r} -> {text[:60]!r}")


if __name__ == "__main__":
    for fixture in ("Game.locres.en", "Game.locres.tr"):
        check(fixture)
