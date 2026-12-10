"""chunk: split extracted entries into numbered translation batches.

Batch format (source): [{id, kind, jp, refs, first_ref}]
Batch format (translation): same entries plus "zh" (and optional "note").
Default batch size is 250 entries, the size that worked well in practice.
"""
from __future__ import annotations

import json
import os

from .errors import InputDataError
from .paths import guard_not_inputs


def infer_kind(entry):
    ref = entry.get("locations", [""])[0]
    if ":plugin." in ref or ref.endswith(":pluginmv"):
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
    try:
        with open(args.extract, encoding="utf-8-sig") as f:
            entries = json.load(f)
    except (UnicodeDecodeError, ValueError) as e:
        raise InputDataError(f"cannot parse {args.extract}: {e}") from e
    if not isinstance(entries, list):
        raise InputDataError(f"{args.extract} is not an extract output list")
    batches = make_batches(entries, size=args.size)
    paths = [os.path.join(args.out_dir, f"batch-{n:03d}.json")
             for n in range(1, len(batches) + 1)]
    # Never overwrite the extract file this run is reading.
    guard_not_inputs(paths, [args.extract],
                     hint="Keep the extract file outside --out-dir or give "
                          "it a name other than batch-NNN.json.")
    os.makedirs(args.out_dir, exist_ok=True)
    for path, batch in zip(paths, batches):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=1)
    print(f"entries: {len(entries)} -> batches: {len(batches)} "
          f"(size {args.size}) in {args.out_dir}")
    return 0
