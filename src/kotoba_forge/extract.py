"""extract: pull every translatable string out of data/*.json."""
from __future__ import annotations

import json
import os
import re
import sys

from . import plugins_js
from .errors import InputDataError
from .paths import guard_outputs
from .walker import classify_data_file, process_data

# Source-language heuristic for Japanese: kana (full- and half-width),
# the iteration mark, or kanji (including extension A/B and the
# compatibility block) present.
JP = re.compile("[\u3005\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff"
                "\uf900-\ufaff\uff66-\uff9f\U00020000-\U0002fa1f]")


def read_json_file(path, label):
    """Parse a JSON file that may start with a UTF-8 BOM."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (UnicodeDecodeError, ValueError) as e:
        raise InputDataError(f"cannot parse {label}: {e}") from e


def extract_plugins_js(path, add, report=None):
    """Collect translatable parameter strings from js/plugins.js through
    the shared walker (the same one backfill uses). Lines that cannot be
    parsed are skipped and listed in ``report["plugins_js_unparsed"]``."""
    pf = plugins_js.read(path)
    plugins_js.extract_strings(pf, add)
    if report is not None:
        report["plugins_js_unparsed"] = [e.name for e in pf.errors]
    return pf


def extract_dir(src_dir, *, include_script_strings=False, plugins_js=None,
                report=None):
    """Return a de-duplicated entry list: [{jp, chars, locations}].

    Script lines (355/655) are skipped by design; objective literals
    inside 122 script operands are handled by the patch layer instead.
    include_script_strings is reserved for a future opt-in pass.
    plugins_js: optional path to the project's js/plugins.js; its
    parameter strings are extracted as well (descriptions are editor-only
    and are not). report: optional dict that receives warnings.
    """
    plugins_path = plugins_js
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

    skipped = []
    for fname in sorted(os.listdir(src_dir)):
        if not fname.lower().endswith(".json"):
            continue
        if classify_data_file(fname) is None:
            skipped.append(fname)
            continue
        data = read_json_file(os.path.join(src_dir, fname), f"data/{fname}")
        process_data(data, fname, add)
    if report is not None:
        report["skipped_data_files"] = skipped
    if plugins_path and os.path.exists(plugins_path):
        extract_plugins_js(plugins_path, add, report)
    return sorted(entries.values(), key=lambda e: e["locations"][0])


def run(args):
    # The output must not land in the source data/, js/, img/, audio/.
    guard_outputs(args.src, [("extract output file", args.out)])
    plugins_js = getattr(args, "plugins_js", None)
    if plugins_js is None:
        candidate = os.path.join(
            os.path.dirname(os.path.abspath(args.src)), "js", "plugins.js")
        plugins_js = candidate if os.path.exists(candidate) else None
    report = {}
    entries = extract_dir(args.src, plugins_js=plugins_js, report=report)
    if report.get("skipped_data_files"):
        print("note: non-standard data files were not extracted (they may "
              "hold plugin keys or identifiers): "
              + ", ".join(report["skipped_data_files"]), file=sys.stderr)
    for name in report.get("plugins_js_unparsed", []):
        print(f"warning: plugins.js entry {name!r} could not be parsed; "
              "its parameters were not extracted", file=sys.stderr)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    total = sum(e["chars"] for e in entries)
    print(f"unique entries: {len(entries)}")
    print(f"unique source chars: {total}")
    print(f"written: {args.out}")
    return 0
