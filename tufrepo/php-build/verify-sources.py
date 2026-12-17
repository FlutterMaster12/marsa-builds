#!/usr/bin/env python3
import hashlib
import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
expected = json.loads(Path(sys.argv[2]).read_text())
lock = json.loads((root / ".lock.json").read_text())

if set(lock) != set(expected):
    sys.exit("FAIL: Source list changed")

for name, entry in sorted(expected.items()):
    current = lock[name]

    if entry["type"] != current["source_type"]:
        sys.exit(f"FAIL: Source type changed: {name}")

    if entry["type"] == "archive":
        if current["filename"] != entry["filename"]:
            sys.exit(f"FAIL: Filename changed: {name}")

        with (root / entry["filename"]).open("rb") as f:
            actual = hashlib.file_digest(f, "sha256").hexdigest()

        if actual != entry["sha256"]:
            sys.exit(f"FAIL: SHA256 mismatch: {name}")

    elif entry["type"] == "git":
        if current["dirname"] != entry["dirname"]:
            sys.exit(f"FAIL: Git directory changed: {name}")

        p = root / entry["dirname"]

        actual = subprocess.check_output(
            ["git", "-C", str(p), "rev-parse", "HEAD"],
            text=True
        ).strip()

        if actual != entry["commit"]:
            sys.exit(f"FAIL: Git commit mismatch: {name}")

        status = subprocess.check_output(
            ["git", "-C", str(p), "status",
             "--porcelain", "--untracked-files=all"],
            text=True
        ).strip()

        if status:
            sys.exit(f"FAIL: Modified Git source: {name}")
    else:
        sys.exit(f"FAIL: Unsupported source: {name}")

    print("PASS:", name)

print(f"ALL {len(expected)} SOURCE CHECKS PASSED")
