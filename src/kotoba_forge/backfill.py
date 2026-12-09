"""backfill: write translations back into a copy of data/*.json.

Safety rules:
  * The source project is never modified; output goes to a build dir.
  * Plugin parameters whose keys are runtime identifiers (see
    walker.DEFAULT_KEEP_KEYS, extendable per project) keep source text.
  * plugins.js is patched structurally: every edited line must survive
    a JSON round-trip check, or it is reported and left untouched.
"""
from __future__ import annotations

import glob
import json
import os

from .walker import DEFAULT_KEEP_KEYS, process_data


def load_dictionary(batches_dir):
    d = {}
    for path in sorted(glob.glob(os.path.join(batches_dir, "batch-*.json"))):
        if "-zh" not in path:
            continue
        src_path = path.replace("-zh.json", ".json")
        src = json.load(open(src_path, encoding="utf-8"))
        zh = json.load(open(path, encoding="utf-8"))
        for a, b in zip(src, zh):
            if b.get("zh"):
                d[a["jp"]] = b["zh"]
    return d


def backfill_dir(src_dir, out_dir, dictionary, keep_keys=None):
    keep = DEFAULT_KEEP_KEYS | set(keep_keys or ())
    stats = {"replaced": 0, "kept_redline": 0}

    def rep(text, loc):
        zh = dictionary.get(text)
        if zh is None or zh == text:
            return None
        if ":plugin." in loc and loc.rsplit(":plugin.", 1)[1] in keep:
            stats["kept_redline"] += 1
            return None
        stats["replaced"] += 1
        return zh

    os.makedirs(out_dir, exist_ok=True)
    for fname in sorted(os.listdir(src_dir)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(src_dir, fname), encoding="utf-8") as f:
            data = json.load(f)
        data = process_data(data, fname, rep)
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    return stats


def deep_replace(o, table):
    if isinstance(o, str):
        t = o.strip()
        if t[:1] in "[{":
            try:
                sub = json.loads(t)
            except Exception:
                sub = None
            if isinstance(sub, (dict, list)):
                return json.dumps(deep_replace(sub, table),
                                  ensure_ascii=False, separators=(",", ":"))
        return table.get(o, o)
    if isinstance(o, dict):
        return {k: deep_replace(v, table) for k, v in o.items()}
    if isinstance(o, list):
        return [deep_replace(v, table) for v in o]
    return o


def patch_plugins_js(raw, table, scope):
    """Return (new_raw, patched_names, roundtrip_failures)."""
    out_lines, patched, rt_fail = [], [], []
    for line in raw.split("\n"):
        ls = line.strip()
        if ls.startswith('{"name":'):
            obj = json.loads(ls.rstrip(","))
            name = obj["name"]
            if json.dumps(obj, ensure_ascii=False,
                          separators=(",", ":")) != ls.rstrip(","):
                rt_fail.append(name)
                out_lines.append(line)
                continue
            if name in scope:
                newp = {k: deep_replace(v, table)
                        for k, v in obj["parameters"].items()}
                if newp != obj["parameters"]:
                    obj = dict(obj)
                    obj["parameters"] = newp
                    patched.append(name)
                    suffix = "," if ls.endswith(",") else ""
                    out_lines.append(json.dumps(
                        obj, ensure_ascii=False, separators=(",", ":")) + suffix)
                    continue
        out_lines.append(line)
    return "\n".join(out_lines), patched, rt_fail


def run(args):
    dictionary = load_dictionary(args.batches)
    print(f"dictionary entries: {len(dictionary)}")
    stats = backfill_dir(args.src, args.out, dictionary)
    print(f"stats: {stats}")
    print(f"written: {args.out}")
    return 0
