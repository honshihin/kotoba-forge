"""extract: pull every translatable string out of data/*.json."""
from __future__ import annotations

import json
import os
import re

from .walker import process_data

# Source-language heuristic for Japanese: kana or kanji present.
JP = re.compile(r"[぀-ヿ一-鿿]")


def _walk_plugin_value(value, loc, fn):
    """Deep-walk one plugins.js parameter value, descending into
    nested JSON strings the way backfill's deep_replace does."""
    if isinstance(value, str):
        t = value.strip()
        if t[:1] in "[{":
            try:
                sub = json.loads(t)
            except Exception:
                sub = None
            if isinstance(sub, (dict, list)):
                _walk_plugin_value(sub, loc, fn)
                return
        fn(value, loc)
    elif isinstance(value, dict):
        for k, v in value.items():
            _walk_plugin_value(v, f"{loc}.{k}", fn)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _walk_plugin_value(v, f"{loc}[{i}]", fn)


def extract_plugins_js(path, add):
    """Collect translatable strings from a js/plugins.js file."""
    raw = open(path, encoding="utf-8").read()
    for line in raw.split("\n"):
        ls = line.strip()
        if not ls.startswith('{"name":'):
            continue
        try:
            obj = json.loads(ls.rstrip(","))
        except Exception:
            continue
        name = obj.get("name", "?")
        if isinstance(obj.get("description"), str):
            add(obj["description"], f"plugins.js:{name}.description")
        for k, v in (obj.get("parameters") or {}).items():
            _walk_plugin_value(v, f"plugins.js:{name}.{k}", add)


def extract_dir(src_dir, *, include_script_strings=False, plugins_js=None):
    """Return a de-duplicated entry list: [{jp, chars, locations}].

    Script lines (355/655) are skipped by design; objective literals
    inside 122 script operands are handled by the patch layer instead.
    include_script_strings is reserved for a future opt-in pass.
    plugins_js: optional path to the project's js/plugins.js; its
    parameter strings and descriptions are extracted as well.
    """
    entries = {}

    def add(text, loc):
        if loc.endswith(":script122"):
            return None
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
    if plugins_js and os.path.exists(plugins_js):
        extract_plugins_js(plugins_js, add)
    return sorted(entries.values(), key=lambda e: e["locations"][0])


def run(args):
    plugins_js = getattr(args, "plugins_js", None)
    if plugins_js is None:
        candidate = os.path.join(
            os.path.dirname(os.path.abspath(args.src)), "js", "plugins.js")
        plugins_js = candidate if os.path.exists(candidate) else None
    entries = extract_dir(args.src, plugins_js=plugins_js)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    total = sum(e["chars"] for e in entries)
    print(f"unique entries: {len(entries)}")
    print(f"unique source chars: {total}")
    print(f"written: {args.out}")
    return 0
