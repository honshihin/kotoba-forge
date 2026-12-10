"""flow: project config (kotoba.toml) + one-command pipeline.

`kotoba init` writes a kotoba.toml; `kotoba run` reads it and drives
extract -> chunk -> qa -> backfill (-> font-subset when fonts are
configured) so a project stops re-typing five long command lines.
"""
from __future__ import annotations

import json
import os
import re
import sys
import types

from . import align, backfill, chunk, extract, font_subset, qa
from .errors import EXIT_FINDINGS, ConfigError
from .paths import guard_not_inputs, guard_outputs, resolve_out_root

TEMPLATE = '''# KOTOBA FORGE project config / 项目配置
# Paths are relative to this file. / 路径相对本文件所在目录。

src_data = "game/data"          # project data/ directory / 游戏 data 目录
batches = "work/batches"        # translation batches / 翻译包目录
build_data = "build/data"       # backfill output: data dir, or a build root / 回填输出
extract_out = "work/entries.json"
glossary = ""                   # locked glossary .md (optional)
patch_tables = ""               # patch tables .json (optional)
keep_keys = ""                  # extra identifier keys, comma-separated
fonts = []                      # e.g. ["game/fonts/mplus.ttf"]
fonts_out = "build/fonts"
'''


def _parse_toml_fallback(text):
    """Tiny parser for the flat config shape above (Python 3.10 has
    no tomllib). Supports strings, ints and string arrays only."""
    cfg = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.split("#")[0].strip()
        if value.startswith("["):
            cfg[key] = re.findall(r'"([^"]*)"', value)
        elif value.startswith('"'):
            cfg[key] = value.strip('"')
        else:
            cfg[key] = int(value)
    return cfg


def load_config(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except FileNotFoundError:
        raise ConfigError(f"config not found: {path} (create one with "
                          "`kotoba init`)") from None
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from e
    try:
        import tomllib
    except ModuleNotFoundError:
        try:
            return _parse_toml_fallback(text)
        except ValueError as e:
            raise ConfigError(f"{path}: cannot parse: {e}") from e
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: cannot parse: {e}") from e


# key -> (accepted types, required)
CONFIG_KEYS = {
    "src_data": (str, True), "batches": (str, True),
    "build_data": (str, True), "extract_out": (str, False),
    "glossary": (str, False), "patch_tables": (str, False),
    "keep_keys": ((str, list), False), "fonts": (list, False),
    "fonts_out": (str, False), "batch_size": (int, False),
}


def validate_config(cfg, base, path):
    """Check types, required keys and input paths; raise ConfigError."""
    name = os.path.basename(path)
    problems = []
    for key, (types_, required) in CONFIG_KEYS.items():
        v = cfg.get(key)
        if v is None or v == "":
            if required:
                problems.append(f"{key} is required")
            continue
        if not isinstance(v, types_) or isinstance(v, bool):
            problems.append(f"{key} has the wrong type "
                            f"({type(v).__name__})")
    for key in ("keep_keys", "fonts"):
        v = cfg.get(key)
        if isinstance(v, list) and not all(isinstance(x, str) for x in v):
            problems.append(f"{key} must contain strings only")
    if isinstance(cfg.get("batch_size"), int) and cfg["batch_size"] <= 0:
        problems.append("batch_size must be a positive integer")
    if not problems:
        src = os.path.join(base, cfg["src_data"])
        if not os.path.isdir(src):
            problems.append(f"src_data is not a directory: {cfg['src_data']}")
        for key in ("glossary", "patch_tables"):
            if cfg.get(key) and not os.path.isfile(os.path.join(base, cfg[key])):
                problems.append(f"{key} not found: {cfg[key]}")
        for f in cfg.get("fonts") or []:
            if not os.path.isfile(os.path.join(base, f)):
                problems.append(f"font not found: {f}")
    if problems:
        raise ConfigError(f"config error in {name}: " + "; ".join(problems))
    for key in cfg:
        if key not in CONFIG_KEYS:
            print(f"warning: {name}: unknown key {key!r} ignored",
                  file=sys.stderr)


def init_run(args):
    path = args.config
    if os.path.exists(path):
        print(f"exists, not overwritten: {path}")
        return 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE)
    print(f"written: {path} — edit the paths, then run: kotoba run")
    return 0


def _keep_keys(v):
    items = v if isinstance(v, list) else (v or "").split(",")
    return [k.strip() for k in items if k.strip()]


def run_pipeline(args):
    cfg_path = os.path.abspath(args.config)
    base = os.path.dirname(cfg_path)
    cfg = load_config(cfg_path)
    validate_config(cfg, base, cfg_path)
    dry = getattr(args, "dry_run", False)

    def rel(key, default=None):
        v = cfg.get(key, default)
        return os.path.join(base, v) if isinstance(v, str) and v else v

    src = rel("src_data")
    batches_dir = rel("batches")
    entries_path = rel("extract_out", "work/entries.json")
    _root, build_data, build_js = resolve_out_root(rel("build_data"))
    fonts = cfg.get("fonts") or []
    fonts_out = rel("fonts_out", "build/fonts")
    font_paths = [os.path.join(base, f) for f in fonts]

    # Check every destination before the first write (KF-201).
    guard_outputs(src, [
        ("extract_out file", entries_path),
        ("batches directory", batches_dir),
        ("output data directory", build_data),
        ("output js directory", build_js),
        ("fonts_out directory", fonts_out if fonts else None),
    ])
    if fonts:
        guard_not_inputs(font_subset.output_paths(fonts_out, font_paths),
                         font_paths)

    print("[1/5] extract")
    plugins_js = os.path.join(os.path.dirname(src), "js", "plugins.js")
    report = {}
    entries = extract.extract_dir(
        src, plugins_js=plugins_js if os.path.exists(plugins_js) else None,
        report=report)
    print(f"  entries: {len(entries)}")
    if report.get("skipped_data_files"):
        print("  non-standard data files not extracted: "
              + ", ".join(report["skipped_data_files"]))
    for name in report.get("plugins_js_unparsed", []):
        print(f"  warning: plugins.js entry {name!r} could not be parsed")

    print("[2/5] chunk")
    made = chunk.make_batches(entries, size=cfg.get("batch_size", 250))
    existing, _ = align.list_batches(batches_dir)
    if existing:
        old = [align.read_batch(os.path.join(batches_dir, n)) for n in existing]
        if not batches_match(existing, old, made):
            _print_stale(existing, old, made, cfg)
            return EXIT_FINDINGS
        if old != made and not dry:
            _write_batches(batches_dir, made)  # only kind/refs/first_ref moved
        print(f"  batches: {len(made)} (match the existing batches)")
    elif dry:
        print(f"  batches: {len(made)} would be written (dry-run)")
    else:
        _write_batches(batches_dir, made)
        print(f"  batches: {len(made)} written")
    if not dry:
        os.makedirs(os.path.dirname(entries_path), exist_ok=True)
        with open(entries_path, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=1)

    _, zh_files = align.list_batches(batches_dir)
    if not zh_files:
        print("no translations yet (batch-*-zh.json). Translate the "
              "batches, then run `kotoba run` again.")
        return 0

    print("[3/5] qa")
    pairs = qa.load_pairs(batches_dir, batches_dir)
    fs = qa.findings(pairs, glossary=qa.load_glossary(rel("glossary") or None))
    qa.print_findings(fs, indent="  ")
    n_err = sum(1 for f in fs if f[0] == "error")
    print(f"  qa: {n_err} errors, "
          f"{sum(1 for f in fs if f[0] == 'warn')} warnings")
    if n_err:
        print("qa failed; backfill skipped")
        return EXIT_FINDINGS

    print("[4/5] backfill")
    dictionary, align_stats = backfill.load_dictionary(batches_dir)
    tables = backfill.load_patch_tables(rel("patch_tables") or None)
    stats = backfill.backfill_dir(
        src, build_data, dictionary, keep_keys=_keep_keys(cfg.get("keep_keys")),
        patch_tables=tables, dry_run=dry, js_dir=build_js,
        dictionary_stats=align_stats)
    backfill.print_report(stats, align_stats, indent="  ")
    rc = 0
    for p in backfill.problems(stats, align_stats):
        print(f"  problem: {p}")
        rc = 0 if getattr(args, "allow_skips", False) else EXIT_FINDINGS
    if dry:
        print("  dry-run: nothing written")

    if fonts and dry:
        print("[5/5] font-subset skipped (dry-run)")
    elif fonts:
        print("[5/5] font-subset")
        ns = types.SimpleNamespace(
            batches=batches_dir, extra_chars=None,
            out_dir=fonts_out, font=font_paths)
        rc = font_subset.run(ns) or rc
    else:
        print("[5/5] font-subset skipped (no fonts configured)")
    return rc


def batches_match(names, old, made):
    """True if existing batches carry the same ids and source texts as a
    fresh chunk (only kind / refs / first_ref may differ)."""
    if names != [f"batch-{n:03d}.json" for n in range(1, len(made) + 1)]:
        return False
    key = lambda batch: [(e.get("id"), e.get("jp")) if isinstance(e, dict)
                         else None for e in batch] if isinstance(batch, list) \
        else None
    return [key(b) for b in old] == [key(b) for b in made]


def _print_stale(names, old, made, cfg):
    old_jp = {e.get("jp") for b in old if isinstance(b, list)
              for e in b if isinstance(e, dict)}
    new_jp = {e["jp"] for b in made for e in b}
    print("  the existing batches no longer match the game data "
          f"({len(new_jp - old_jp)} new texts, {len(old_jp - new_jp)} gone, "
          f"{len(names)} batch files on disk vs {len(made)} now).")
    print("  Nothing was overwritten. To carry the translations over:")
    b = cfg["batches"].rstrip("/\\")
    print(f"    kotoba extract --src {cfg['src_data']} --out {b}-new/entries.json")
    print(f"    kotoba chunk --extract {b}-new/entries.json --out-dir {b}-new")
    print(f"    kotoba remap --old {b} --new {b}-new --out {b}-remapped")
    print(f"  then review {b}-remapped and point `batches` at it. If nothing"
          " is translated yet, deleting the old batch files is enough.")


def _write_batches(batches_dir, made):
    os.makedirs(batches_dir, exist_ok=True)
    for n, batch in enumerate(made, 1):
        with open(os.path.join(batches_dir, f"batch-{n:03d}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=1)


_same_alignment = batches_match  # backwards-compatible private name
