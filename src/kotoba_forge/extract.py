"""extract: pull every translatable string out of data/*.json."""
from __future__ import annotations

import json
import os
import re

from .walker import process_data

# Source-language heuristic for Japanese: kana or kanji present.
JP = re.compile(r"[぀-ヿ一-鿿]")


def extract_dir(src_dir, *, include_script_strings=False):
    """Return a de-duplicated entry list: [{jp, chars, locations}].

    Script lines (355/655) are skipped by design; objective literals
    inside 122 script operands are handled by the patch layer instead.
    include_script_strings is reserved for a future opt-in pass.
    """
    entries = {}

    def add(text, loc):
        if not isinstance(text, str) or not text.strip():
            return None
        if not JP.search(text):
            return None
        e = entries.get(text)
        if e is None:
            entries[text] = {"jp": text, "chars": len(text), "locations": [loc]}
        elif loc not in e["locations"] and len(e["locations"]) < 6:
            e["locations"].append(loc)
        return None

    for fname in sorted(os.listdir(src_dir)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(src_dir, fname), encoding="utf-8") as f:
            data = json.load(f)
        process_data(data, fname, add)
    return sorted(entries.values(), key=lambda e: e["locations"][0])


def run(args):
    entries = extract_dir(args.src)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    total = sum(e["chars"] for e in entries)
    print(f"unique entries: {len(entries)}")
    print(f"unique source chars: {total}")
    print(f"written: {args.out}")
    return 0
