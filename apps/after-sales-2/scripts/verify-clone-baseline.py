#!/usr/bin/env python3
"""Verify the recorded source snapshot and the independent initial clone."""

import hashlib
import json
from pathlib import Path
import sys


app = Path(__file__).resolve().parents[1]
root = app.parents[1]
baseline = json.loads((app / "clone-baseline.json").read_text())
source = root / "apps" / baseline["sourceApp"]
failures = []
source_changes = []

for entry in baseline["files"]:
    copied = app / entry["target"]
    original = source / entry["source"]
    if not copied.is_file() or copied.is_symlink():
        failures.append(f"Missing or linked clone file: {entry['target']}")
        continue
    if hashlib.sha256(copied.read_bytes()).hexdigest() != entry["cloneSha256"]:
        failures.append(f"Clone changed since initial snapshot: {entry['target']}")
    if original.is_file():
        if original.samefile(copied):
            failures.append(f"Source and clone share a file: {entry['target']}")
        if hashlib.sha256(original.read_bytes()).hexdigest() != entry["sourceSha256"]:
            source_changes.append(entry["source"])
    else:
        source_changes.append(entry["source"])

for failure in failures:
    print(failure)
print(f"Verified {len(baseline['files'])} files from {baseline['createdAt']}.")
print(f"Original files changed since snapshot: {len(source_changes)}")
if source_changes:
    print("The source snapshot remains recorded in clone-baseline.json.")
sys.exit(1 if failures else 0)
