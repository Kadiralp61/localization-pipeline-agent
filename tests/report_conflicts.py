"""Write a readable report of shared-slot translation conflicts."""
import json
import sys
from collections import Counter, defaultdict

source, target = sys.argv[1:3]
rows = [json.loads(line) for line in open(source, encoding="utf-8") if line.strip()]
slots = defaultdict(list)
for row in rows:
    slots[row["string_index"]].append(row)

conflicts = {
    index: group
    for index, group in slots.items()
    if len(group) > 1 and len({r["translation"] for r in group}) > 1
}
with open(target, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(f"Toplam çakışan slot: {len(conflicts)}\n\n")
    for index, group in sorted(conflicts.items()):
        counts = Counter(r["translation"] for r in group)
        suggestion, _ = counts.most_common(1)[0]
        fh.write(f"string_index {index} | kaynak={group[0]['source'][:120]!r}\n")
        fh.write(f"  öneri (en sık): {suggestion!r}\n")
        for text, count in counts.most_common():
            origins = sorted({r["origin"] for r in group if r["translation"] == text})
            ids = [r["id"] for r in group if r["translation"] == text][:3]
            fh.write(f"    {count:>2}x {text!r} | origin={origins} | id={ids}\n")
        fh.write("\n")
print(f"wrote {len(conflicts)} conflicts -> {target}")
