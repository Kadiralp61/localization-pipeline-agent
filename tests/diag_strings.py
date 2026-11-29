import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.locres import parse_locres  # noqa: E402

FIXTURES = os.environ.get(
    "LPA_FIXTURES",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"),
)
data = open(os.path.join(FIXTURES, "Game.locres.en"), "rb").read()
locres = parse_locres(data)
diffs = []
for ns in locres.namespaces:
    if ns.name.serialized() != ns.name.raw:
        diffs.append(("namespace", ns.name))
    for entry in ns.entries:
        if entry.key.serialized() != entry.key.raw:
            diffs.append(("key", entry.key))
for item in locres.string_table:
    if item.text.serialized() != item.text.raw:
        diffs.append(("table", item.text))
print("differing strings:", len(diffs))
for kind, s in diffs[:25]:
    print(
        kind,
        "value=", repr(s.value[:80]),
        "rawlen=", len(s.raw),
        "newlen=", len(s.serialized()),
        "raw_head=", s.raw[:12].hex(),
        "new_head=", s.serialized()[:12].hex(),
    )
