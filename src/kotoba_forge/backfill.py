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
    """Build the {source: translation} dictionary, aligning batch
    entries by their stable id — never by position. A translation
    entry whose id is unknown, or whose source text no longer matches
    the source batch, is skipped (and counted in the returned stats).
    Returns (dictionary, {"aligned": n, "skipped": n})."""
    d, stats = {}, {"aligned": 0, "skipped": 0}
    for path in sorted(glob.glob(os.path.join(batches_dir, "batch-*.json"))):
        if "-zh" not in path:
            continue
        src_path = path.replace("-zh.json", ".json")
        if not os.path.exists(src_path):
            stats["skipped"] += 1
            continue
        src = json.load(open(src_path, encoding="utf-8"))
        zh = json.load(open(path, encoding="utf-8"))
        src_by_id = {e["id"]: e for e in src}
        for b in zh:
            a = src_by_id.get(b.get("id"))
            if a is None or (b.get("jp") and b["jp"] != a["jp"]):
                stats["skipped"] += 1
                continue
            if b.get("zh"):
                d[a["jp"]] = b["zh"]
                stats["aligned"] += 1
    return d, stats


def load_patch_tables(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def backfill_dir(src_dir, out_dir, dictionary, keep_keys=None,
                 patch_tables=None, dry_run=False):
    keep = DEFAULT_KEEP_KEYS | set(keep_keys or ())
    tables = patch_tables or {}
    script_operands = tables.get("script_operands") or {}
    stats = {"replaced": 0, "kept_redline": 0, "script_operands": 0,
             "plugins_patched": [], "plugins_rt_fail": []}

    def rep(text, loc):
        if loc.endswith(":script122"):
            new = text
            for old, repl in script_operands.items():
                if old in new:
                    new = new.replace(old, repl)
            if new != text:
                stats["script_operands"] += 1
                return new
            return None
        zh = dictionary.get(text)
        if zh is None or zh == text:
            return None
        if ":plugin." in loc and loc.rsplit(":plugin.", 1)[1] in keep:
            stats["kept_redline"] += 1
            return None
        stats["replaced"] += 1
        return zh

    if not dry_run:
        os.makedirs(out_dir, exist_ok=True)
    for fname in sorted(os.listdir(src_dir)):
        if not fname.endswith(".json"):
            continue
        with open(os.path.join(src_dir, fname), encoding="utf-8") as f:
            data = json.load(f)
        data = process_data(data, fname, rep)
        if not dry_run:
            with open(os.path.join(out_dir, fname), "w",
                      encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)

    # plugins.js: patch the sibling js/plugins.js structurally.
    src_plugins = os.path.join(
        os.path.dirname(os.path.abspath(src_dir)), "js", "plugins.js")
    if os.path.exists(src_plugins):
        raw = open(src_plugins, encoding="utf-8").read()
        scope = tables.get("plugin_scope")
        if scope is None:
            scope = set()
            for line in raw.split("\n"):
                ls = line.strip()
                if ls.startswith('{"name":'):
                    try:
                        scope.add(json.loads(ls.rstrip(","))["name"])
                    except Exception:
                        pass
        new_raw, patched, rt_fail = patch_plugins_js(
            raw, dictionary, set(scope))
        stats["plugins_patched"] = patched
        stats["plugins_rt_fail"] = rt_fail
        if patched and not dry_run:
            out_plugins = os.path.join(
                os.path.dirname(os.path.abspath(out_dir)), "js")
            os.makedirs(out_plugins, exist_ok=True)
            with open(os.path.join(out_plugins, "plugins.js"), "w",
                      encoding="utf-8") as f:
                f.write(new_raw)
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
                new_sub = deep_replace(sub, table)
                if new_sub != sub:
                    return json.dumps(new_sub, ensure_ascii=False,
                                      separators=(",", ":"))
                return o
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
    dictionary, align = load_dictionary(args.batches)
    print(f"dictionary entries: {len(dictionary)} "
          f"(aligned {align['aligned']}, skipped {align['skipped']})")
    keep_keys = [k.strip() for k in (args.keep_keys or "").split(",")
                 if k.strip()]
    tables = load_patch_tables(getattr(args, "patch_tables", None))
    dry = getattr(args, "dry_run", False)
    stats = backfill_dir(args.src, args.out, dictionary,
                         keep_keys=keep_keys, patch_tables=tables,
                         dry_run=dry)
    print(f"stats: {stats}")
    print("dry-run: nothing written" if dry else f"written: {args.out}")
    return 0
