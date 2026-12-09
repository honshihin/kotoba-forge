"""flow: project config (kotoba.toml) + one-command pipeline.

`kotoba init` writes a kotoba.toml; `kotoba run` reads it and drives
extract -> chunk -> qa -> backfill (-> font-subset when fonts are
configured) so a project stops re-typing five long command lines.
"""
from __future__ import annotations

import glob
import json
import os
import re
import types

from . import backfill, chunk, extract, font_subset, qa

TEMPLATE = '''# KOTOBA FORGE project config / 项目配置
# Paths are relative to this file. / 路径相对本文件所在目录。

src_data = "game/data"          # project data/ directory / 游戏 data 目录
batches = "work/batches"        # translation batches / 翻译包目录
build_data = "build/data"       # backfill output / 回填输出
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
    text = open(path, encoding="utf-8").read()
    try:
        import tomllib
        return tomllib.loads(text)
    except ModuleNotFoundError:
        return _parse_toml_fallback(text)


def init_run(args):
    path = args.config
    if os.path.exists(path):
        print(f"exists, not overwritten: {path}")
        return 1
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE)
    print(f"written: {path} — edit the paths, then run: kotoba run")
    return 0


def run_pipeline(args):
    cfg_path = os.path.abspath(args.config)
    base = os.path.dirname(cfg_path)
    cfg = load_config(cfg_path)

    def rel(key, default=None):
        v = cfg.get(key, default)
        return os.path.join(base, v) if isinstance(v, str) and v else v

    src = rel("src_data")
    batches_dir = rel("batches")
    entries_path = rel("extract_out", "work/entries.json")
    os.makedirs(os.path.dirname(entries_path), exist_ok=True)
    os.makedirs(batches_dir, exist_ok=True)

    print("[1/5] extract")
    plugins_js = os.path.join(os.path.dirname(src), "js", "plugins.js")
    entries = extract.extract_dir(
        src, plugins_js=plugins_js if os.path.exists(plugins_js) else None)
    with open(entries_path, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=1)
    print(f"  entries: {len(entries)}")

    print("[2/5] chunk")
    made = chunk.make_batches(entries, size=int(cfg.get("batch_size", 250)))
    for n, batch in enumerate(made, 1):
        with open(os.path.join(batches_dir, f"batch-{n:03d}.json"), "w",
                  encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=1)
    print(f"  batches: {len(made)}")

    zh_files = glob.glob(os.path.join(batches_dir, "batch-*-zh.json"))
    if not zh_files:
        print("no translations yet (batch-*-zh.json). Translate the "
              "batches, then run `kotoba run` again.")
        return 0

    print("[3/5] qa")
    pairs = qa.load_pairs(batches_dir, batches_dir)
    errors, warnings = qa.check_pairs(
        pairs, glossary=qa.load_glossary(rel("glossary") or None))
    for w in warnings:
        print("  WARN ", w)
    for e in errors:
        print("  ERROR", e)
    print(f"  qa: {len(errors)} errors, {len(warnings)} warnings")
    if errors:
        print("qa failed; backfill skipped")
        return 1

    print("[4/5] backfill")
    dictionary, align = backfill.load_dictionary(batches_dir)
    keep = [k.strip() for k in (cfg.get("keep_keys") or "").split(",")
            if k.strip()]
    tables = backfill.load_patch_tables(rel("patch_tables") or None)
    stats = backfill.backfill_dir(
        src, rel("build_data"), dictionary, keep_keys=keep,
        patch_tables=tables, dry_run=getattr(args, "dry_run", False))
    print(f"  dictionary: {len(dictionary)} (skipped {align['skipped']})")
    print(f"  stats: {stats}")

    fonts = cfg.get("fonts") or []
    if fonts:
        print("[5/5] font-subset")
        ns = types.SimpleNamespace(
            batches=batches_dir, extra_chars=None,
            out_dir=rel("fonts_out", "build/fonts"),
            font=[os.path.join(base, f) for f in fonts])
        return font_subset.run(ns)
    print("[5/5] font-subset skipped (no fonts configured)")
    return 0
