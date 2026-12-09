"""chunk: split extracted entries into numbered translation batches.

Batch format (source): [{id, kind, jp, refs, first_ref}]
Batch format (translation): same entries plus "zh" (and optional "note").
Default batch size is 250 entries, the size that worked well in practice.
"""
from __future__ import annotations

import json
import os


def infer_kind(entry):
    ref = entry.get("locations", [""])[0]
    if ":plugin." in ref:
        return "plugin"
    if ref.endswith(".name") or ":namebox" in ref or ":rename" in ref:
        return "name"
    return "text"


def make_batches(entries, size=250):
    items = []
    for i, e in enumerate(entries, 1):
        locs = e.get("locations", [])
        items.append({
            "id": f"T{i:05d}",
            "kind": infer_kind(e),
            "jp": e["jp"],
            "refs": len(locs),
            "first_ref": locs[0] if locs else "",
        })
    return [items[i:i + size] for i in range(0, len(items), size)]


def run(args):
    with open(args.extract, encoding="utf-8") as f:
        entries = json.load(f)
    batches = make_batches(entries, size=args.size)
    os.makedirs(args.out_dir, exist_ok=True)
    for n, batch in enumerate(batches, 1):
        path = os.path.join(args.out_dir, f"batch-{n:03d}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=1)
    print(f"entries: {len(entries)} -> batches: {len(batches)} "
          f"(size {args.size}) in {args.out_dir}")
    return 0
