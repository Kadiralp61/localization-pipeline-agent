import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.locres import parse_locres  # noqa: E402
from lpa.strings import extract_strings, find_placeholders, write_jsonl  # noqa: E402

FIXTURES = os.environ.get(
    "LPA_FIXTURES",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"),
)
data = open(os.path.join(FIXTURES, "Game.locres.en"), "rb").read()
locres = parse_locres(data)
records = extract_strings(locres)
out = os.path.join(os.path.dirname(FIXTURES), "strings.en.jsonl")
print("wrote", write_jsonl(records, out), "records to", out)
print("by namespace:", Counter(r.namespace or "(default)" for r in records))
shared = [r for r in records if r.shared_refs > 1]
print("records sharing a string-table slot:", len(shared))
print("shared across namespaces:", len([r for r in shared if len(r.shared_scopes) > 1]))
with_placeholders = [r for r in records if find_placeholders(r.source)]
print("records with placeholders:", len(with_placeholders))
print("placeholder samples:")
for r in with_placeholders[:8]:
    print(f"  [{r.namespace}] {r.source[:100]!r} -> {find_placeholders(r.source)}")
print("longest sources:")
for r in sorted(records, key=lambda x: len(x.source), reverse=True)[:5]:
    print(f"  [{r.namespace}] len={len(r.source)} {r.source[:160]!r}")
