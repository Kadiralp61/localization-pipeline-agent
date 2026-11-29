"""Dry-run helper: resolve shared-slot conflicts deterministically for tests only.

The real pipeline never does this automatically; it stops and asks.
"""
import json
import sys

source, target = sys.argv[1:3]
rows = [json.loads(line) for line in open(source, encoding="utf-8") if line.strip()]
canonical = {}
for row in rows:
    canonical.setdefault(row["string_index"], row["translation"])
resolved = 0
for row in rows:
    if row["translation"] != canonical[row["string_index"]]:
        row["translation"] = canonical[row["string_index"]]
        resolved += 1
with open(target, "w", encoding="utf-8", newline="\n") as fh:
    for row in rows:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
print(f"resolved {resolved} rows; wrote {len(rows)} rows -> {target}")
