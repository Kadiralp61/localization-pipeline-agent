"""Report shared string-table slots with differing proposed translations."""
import json
import os
import sys
from collections import defaultdict

path = (
    sys.argv[1]
    if len(sys.argv) > 1
    else os.environ.get("LPA_TRANSLATIONS", "strings.tr.jsonl")
)
rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
slots = defaultdict(list)
for row in rows:
    slots[row["string_index"]].append(row)

shared = {i: r for i, r in slots.items() if len(r) > 1}
conflicts = {
    i: r for i, r in shared.items() if len({x.get("translation") for x in r}) > 1
}
cross_ns = {
    i: r for i, r in shared.items() if len({x["namespace"] for x in r}) > 1
}
print(f"shared slots: {len(shared)}")
print(f"shared slots spanning namespaces: {len(cross_ns)}")
print(f"slots with differing translations: {len(conflicts)}")
for index, group in list(conflicts.items())[:10]:
    print(f"  index {index}: {len(group)} refs")
    for row in group[:4]:
        print(f"    [{row['namespace'] or '(default)'}] {row['translation'][:60]!r}")
