"""Extract one entry from a pak into a local file for verify checks."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lpa.pak import PyUePakAdapter  # noqa: E402

pak_path, internal_path, out_path = sys.argv[1:4]
data = PyUePakAdapter(pak_path).read_file(internal_path)
with open(out_path, "wb") as fh:
    fh.write(data)
print(f"extracted {len(data)} bytes -> {out_path}")
