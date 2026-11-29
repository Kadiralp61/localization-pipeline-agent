"""Dry-run integration check: no network, no real translation, no game writes."""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.locres import parse_locres, serialize_locres  # noqa: E402
from lpa.reference import apply_reference, build_reference_map  # noqa: E402
from lpa.scope import apply_scope  # noqa: E402
from lpa.strings import extract_strings, find_placeholders  # noqa: E402
from lpa.validate import validate_binary, validate_records  # noqa: E402

FIXTURES = os.environ.get(
    "LPA_FIXTURES",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures"),
)
en_bytes = open(os.path.join(FIXTURES, "Game.locres.en"), "rb").read()
tr_bytes = open(os.path.join(FIXTURES, "Game.locres.tr"), "rb").read()

en = parse_locres(en_bytes)
tr = parse_locres(tr_bytes)
records = extract_strings(en)
scope = apply_scope(records)
print(scope.report())

ref = apply_reference(scope.included, build_reference_map(tr))
print(ref.report())
model_rows = [
    {
        "id": r.id,
        "namespace": r.namespace,
        "key": r.key,
        "source": r.source,
        "string_index": r.string_index,
        "shared_scopes": r.shared_scopes,
        "translation": r.translation,
        "origin": r.origin,
    }
    for r in scope.included
]
for row in model_rows:
    if not row["translation"]:
        row["translation"] = "TR:" + row["source"]
        row["origin"] = "manual"

# Gate check: raw proposals contain conflicting translations for shared slots.
raw_report = validate_records(model_rows)
conflicts = [error for error in raw_report.errors if "farklı çeviri" in error]
print(f"slot conflict gate: {len(conflicts)} çakışma yakalandı")
if not conflicts:
    raise SystemExit(1)

# Synthetic resolution for this dry run only: one translation per slot.
# The real pipeline uses `lpa resolve --policy majority` with an audited log.
canonical = {}
for row in model_rows:
    canonical.setdefault(row["string_index"], row["translation"])
for row in model_rows:
    row["translation"] = canonical[row["string_index"]]

report = validate_records(model_rows)
print(report.report())
if not report.ok:
    raise SystemExit(1)

changes = {}
working = parse_locres(en_bytes)
for row in model_rows:
    index = row["string_index"]
    if index not in changes:
        changes[index] = en.string_table[index].text.value
    working.string_table[index].text.set_value(row["translation"])
output = serialize_locres(working)
binary_report = validate_binary(en_bytes, output, changes)
print(binary_report.report())
if not binary_report.ok:
    raise SystemExit(1)
print(f"OUTPUT bytes={len(output)} changed_slots={len(changes)}")

# Negative gate check: deliberately drop a placeholder from one translation.
bad = [dict(row) for row in model_rows]
victim = next(
    r
    for r in bad
    if find_placeholders(r["source"])
    and find_placeholders(r["translation"]) == find_placeholders(r["source"])
)
victim["translation"] = victim["translation"].replace("{", "(").replace("}", ")")
bad_report = validate_records(bad)
print("negative gate ok:", not bad_report.ok, "|", bad_report.errors[:1])
if bad_report.ok:
    raise SystemExit(1)
