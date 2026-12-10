"""backfill: write translations back into a copy of data/*.json.

Safety rules:
  * The source project is never modified; output goes to a build dir.
    Before anything is written, every destination is checked against
    the source data/, js/, img/ and audio/ trees (see paths.py).
  * Plugin parameters whose keys are runtime identifiers (see
    walker.DEFAULT_KEEP_KEYS, extendable per project) keep source text.
  * plugins.js is patched structurally: every edited line must survive
    a JSON round-trip check, or it is reported and left untouched.
"""
from __future__ import annotations

import hashlib
import json
import os

from . import __version__, align
from .errors import InputDataError
from .fsio import Stage
from .paths import guard_backfill, resolve_out_root
from . import plugins_js
from .walker import (DEFAULT_KEEP_KEYS, classify_data_file, is_plugin_slot,
                     leaf_key, process_data)

BOM = b"\xef\xbb\xbf"


def load_dictionary(batches_dir):
    """Build the {source: translation} dictionary, aligning batch
    entries by id AND source text (see align.py). Entries with an
    unknown id, a missing or stale "jp", duplicates or a wrong type are
    skipped and counted. Returns (dictionary, stats) with ``aligned``,
    ``skipped`` and ``untranslated``."""
    return align.load_dictionary(batches_dir)


def load_patch_tables(path):
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            tables = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise InputDataError(f"cannot read patch tables: {e}") from e
    if not isinstance(tables, dict):
        raise InputDataError("patch tables must be a JSON object")
    return tables


def backfill_dir(src_dir, out_dir, dictionary, keep_keys=None,
                 patch_tables=None, dry_run=False, js_dir=None,
                 dictionary_stats=None):
    """Write translated data files into ``out_dir`` (the data directory
    itself) and a patched plugins.js into ``js_dir`` (default: the
    sibling ``js/`` of ``out_dir``).

    Raises paths.UnsafeOutputError, before writing anything, when either
    destination overlaps the source project's protected trees. The
    check also runs under dry_run, so a preview reports the refusal the
    real run would hit.

    Outputs are staged and validated first, then installed together
    with ``build-manifest.json`` in the build root (see fsio.py for the
    exact guarantees). Files without any replacement are copied byte
    for byte. Raises errors.InputDataError if a source file cannot be
    parsed; the existing build is then left untouched.
    """
    if js_dir is None:
        js_dir = os.path.join(os.path.dirname(os.path.abspath(out_dir)), "js")
    guard_backfill(src_dir, out_dir, js_dir)
    keep = DEFAULT_KEEP_KEYS | set(keep_keys or ())
    tables = patch_tables or {}
    script_operands = tables.get("script_operands") or {}
    text_slots = text_slot_strings(src_dir)
    stats = {"replaced": 0, "kept_redline": 0, "kept_collision": 0,
             "script_operands": 0,
             "plugins_patched": [], "plugins_changes": {},
             "plugins_rt_fail": [], "plugins_unparsed": [],
             "plugins_js_error": None, "unknown_data_files": []}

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
        if leaf_key(loc) in keep:
            stats["kept_redline"] += 1
            return None
        if is_plugin_slot(loc) and text in text_slots:
            # Same source text is also dialogue / a name / a term: its
            # translation was chosen for that context. Inside a plugin
            # parameter it may be an identifier, so keep the source.
            stats["kept_collision"] += 1
            return None
        stats["replaced"] += 1
        return zh

    root = os.path.dirname(os.path.abspath(out_dir))
    stage = None if dry_run else Stage(root)
    try:
        manifest = _build(src_dir, out_dir, js_dir, root, rep, dictionary,
                          tables, stats, stage)
        if stage is not None:
            _validate(stage)
            stage.add(os.path.join(root, MANIFEST_NAME), _dump_manifest(
                manifest, stats, dictionary_stats))
            stage.install()
    finally:
        if stage is not None:
            stage.cleanup()
    return stats


MANIFEST_NAME = "build-manifest.json"


def text_slot_strings(src_dir):
    """Every source string that occurs in at least one non-plugin slot
    (dialogue, choices, names, database text, System terms ...) of the
    data files. Uses the same walker as extract and backfill; all
    plugins.js slots are plugin slots, so that file is not needed."""
    seen = set()

    def note(text, loc):
        if not is_plugin_slot(loc) and not loc.endswith(":script122"):
            seen.add(text)
        return None
    for fname in sorted(os.listdir(src_dir)):
        if classify_data_file(fname) is None:
            continue
        _raw, data = _read_json_bytes(os.path.join(src_dir, fname),
                                      f"data/{fname}")
        process_data(data, fname, note)
    return seen


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _rel(path, root):
    return os.path.relpath(os.path.abspath(path), root).replace(os.sep, "/")


def _read_json_bytes(path, label):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw, json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise InputDataError(f"cannot parse {label}: {e}") from e


def _build(src_dir, out_dir, js_dir, root, rep, dictionary, tables, stats,
           stage):
    """Compute every output; stage it unless this is a dry run.
    Returns the manifest skeleton (relative names and hashes only)."""
    manifest = {"source": [], "outputs": []}
    for fname in sorted(os.listdir(src_dir)):
        if not fname.lower().endswith(".json"):
            continue
        path = os.path.join(src_dir, fname)
        if classify_data_file(fname) is None:
            # Not walked; copied unchanged so the build stays complete.
            with open(path, "rb") as f:
                raw = f.read()
            stats["unknown_data_files"].append(fname)
            changed, out = False, raw
        else:
            raw, data = _read_json_bytes(path, f"data/{fname}")
            before = stats["replaced"] + stats["script_operands"]
            data = process_data(data, fname, rep)
            changed = stats["replaced"] + stats["script_operands"] != before
            out = json.dumps(data, ensure_ascii=False).encode("utf-8") \
                if changed else raw
            if changed and raw.startswith(BOM):
                out = BOM + out  # keep the source file's BOM
        manifest["source"].append({"file": "data/" + fname,
                                   "sha256": _sha256(raw)})
        target = os.path.join(out_dir, fname)
        manifest["outputs"].append({"file": _rel(target, root),
                                    "sha256": _sha256(out),
                                    "changed": changed})
        if stage is not None:
            stage.add(target, out)

    # plugins.js: patch the sibling js/plugins.js structurally, through
    # the same walker extract uses.
    src_plugins = os.path.join(
        os.path.dirname(os.path.abspath(src_dir)), "js", "plugins.js")
    if os.path.exists(src_plugins):
        pf = plugins_js.read(src_plugins)
        with open(src_plugins, "rb") as f:
            manifest["source"].append({"file": "js/plugins.js",
                                       "sha256": _sha256(f.read())})
        scope = tables.get("plugin_scope")
        replaced_before = stats["replaced"]
        out, res = plugins_js.patch(
            pf, rep, set(scope) if scope is not None else None)
        # count only replacements that are actually written
        stats["replaced"] = replaced_before + (
            sum(res["changes"].values()) if out is not None else 0)
        stats["plugins_patched"] = res["patched"]
        stats["plugins_changes"] = res["changes"]
        stats["plugins_rt_fail"] = res["rt_fail"]
        stats["plugins_unparsed"] = res["unparsed"]
        stats["plugins_js_error"] = res["error"]
        if out is not None:
            target = os.path.join(js_dir, "plugins.js")
            manifest["outputs"].append({"file": _rel(target, root),
                                        "sha256": _sha256(out),
                                        "changed": True})
            if stage is not None:
                stage.add(target, out)
    return manifest


def _validate(stage):
    """Re-read every staged file before anything is installed."""
    for staged, target in stage.items:
        with open(staged, "rb") as f:
            data = f.read()
        if target.endswith(".json"):
            try:
                json.loads(data.decode("utf-8-sig"))
            except (UnicodeDecodeError, ValueError) as e:
                raise RuntimeError(
                    f"staged {os.path.basename(target)} does not parse: {e}")
        elif target.endswith("plugins.js"):
            if plugins_js.PluginsFile(data).whole is None:
                raise RuntimeError("staged plugins.js does not parse")


def _dump_manifest(manifest, stats, dictionary_stats):
    doc = {
        "schema": "kotoba-forge/build-manifest",
        "schema_version": 1,
        "tool": {"name": "kotoba-forge", "version": __version__},
        "source": manifest["source"],
        "outputs": manifest["outputs"],
        "dictionary": dict(dictionary_stats or {}),
        "stats": {k: v for k, v in stats.items()},
    }
    return (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def patch_plugins_js(raw, table, scope, keep_keys=None):
    """Compatibility helper: patch plugins.js text with a plain
    {source: translation} table, honouring the identifier keys at any
    depth. Returns (new_raw, patched_names, roundtrip_failures)."""
    keep = DEFAULT_KEEP_KEYS | set(keep_keys or ())

    def fn(text, loc):
        if leaf_key(loc) in keep:
            return None
        return table.get(text)
    pf = plugins_js.PluginsFile(raw.encode("utf-8"))
    out, res = plugins_js.patch(pf, fn, set(scope))
    new_raw = out.decode("utf-8") if out is not None else raw
    return new_raw, res["patched"], res["rt_fail"]


def problems(stats, align_stats):
    """Reasons the backfill result needs attention (exit code 1)."""
    out = []
    if align_stats.get("skipped"):
        out.append(f"{align_stats['skipped']} translation entries were "
                   "skipped (unknown id, missing or stale jp, duplicate, "
                   "wrong type); run kotoba qa for details")
    if stats.get("plugins_rt_fail"):
        out.append("plugins whose patched parameters failed the structure "
                   "check were left untranslated: "
                   + ", ".join(stats["plugins_rt_fail"]))
    if stats.get("plugins_unparsed"):
        out.append("plugins.js lines that could not be parsed: "
                   + ", ".join(stats["plugins_unparsed"]))
    if stats.get("plugins_js_error"):
        out.append(stats["plugins_js_error"])
    return out


def print_report(stats, align_stats, indent=""):
    """Fixed-format summary lines (stable prefixes, easy to grep)."""
    a = align_stats
    lines = [
        f"dictionary: {a.get('aligned', 0)} entries used "
        f"(skipped {a.get('skipped', 0)}, untranslated "
        f"{a.get('untranslated', 0)})",
        f"replaced: {stats['replaced']}",
        f"kept, identifier key: {stats['kept_redline']}",
        f"kept, same text also used outside plugins: {stats['kept_collision']}",
        f"script operands rewritten: {stats['script_operands']}",
        "plugins.js patched: " + (", ".join(
            f"{n} ({c})" for n, c in stats["plugins_changes"].items()) or "-"),
    ]
    if stats["unknown_data_files"]:
        lines.append("non-standard data files copied unchanged: "
                     + ", ".join(stats["unknown_data_files"]))
    for line in lines:
        print(indent + line)


def run(args):
    tables = load_patch_tables(getattr(args, "patch_tables", None))
    dictionary, align_stats = load_dictionary(args.batches)
    keep_keys = [k.strip() for k in (args.keep_keys or "").split(",")
                 if k.strip()]
    dry = getattr(args, "dry_run", False)
    root, data_dir, js_dir = resolve_out_root(args.out)
    stats = backfill_dir(args.src, data_dir, dictionary,
                         keep_keys=keep_keys, patch_tables=tables,
                         dry_run=dry, js_dir=js_dir,
                         dictionary_stats=align_stats)
    print_report(stats, align_stats)
    if dry:
        print("dry-run: nothing written")
    else:
        print(f"written: {data_dir}")
        if stats["plugins_patched"]:
            print(f"written: {os.path.join(js_dir, 'plugins.js')}")
        print(f"written: {os.path.join(root, MANIFEST_NAME)}")
    found = problems(stats, align_stats)
    for p in found:
        print(f"problem: {p}")
    if found and not getattr(args, "allow_skips", False):
        print("backfill finished with problems (exit 1); pass --allow-skips "
              "to accept them")
        return 1
    return 0
