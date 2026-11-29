"""Create a synthetic translated JSONL for dry-run validation only."""
import json
import sys

source, target = sys.argv[1:3]
rows = [json.loads(line) for line in open(source, encoding="utf-8") if line.strip()]
filled = 0
for row in rows:
    if not row.get("translation"):
        row["translation"] = "TR:" + row["source"]
        row["origin"] = "manual"
        filled += 1
with open(target, "w", encoding="utf-8", newline="\n") as fh:
    for row in rows:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
print(f"synthetic translations added: {filled}; rows: {len(rows)}")
