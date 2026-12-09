"""KOTOBA FORGE command line: extract -> chunk -> qa -> backfill,
plus font-subset. Run `kotoba --help` or `python -m kotoba_forge`."""
from __future__ import annotations

import argparse

from . import backfill, chunk, extract, flow, font_subset, qa


def build_parser():
    p = argparse.ArgumentParser(
        prog="kotoba",
        description="Translate RPG Maker MV/MZ games — without breaking them. "
                    "翻，不坏。")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="extract strings from data/*.json")
    e.add_argument("--src", required=True, help="project data/ directory")
    e.add_argument("--out", required=True, help="output JSON file")
    e.add_argument("--plugins-js",
                   help="js/plugins.js path (default: auto-detect "
                        "next to the data/ directory)")
    e.set_defaults(func=extract.run)

    c = sub.add_parser("chunk", help="split extracted entries into batches")
    c.add_argument("--extract", required=True, help="extract output JSON")
    c.add_argument("--out-dir", required=True)
    c.add_argument("--size", type=int, default=250,
                   help="entries per batch (default 250)")
    c.set_defaults(func=chunk.run)

    q = sub.add_parser("qa", help="mechanical checks on batch pairs")
    q.add_argument("--src-dir", required=True, help="source batches dir")
    q.add_argument("--zh-dir", required=True, help="translation batches dir")
    q.add_argument("--glossary", help="locked glossary (Markdown table)")
    q.add_argument("--contamination-file",
                   help="one forbidden phrase per line")
    q.add_argument("--max-width", type=int, default=104)
    q.set_defaults(func=qa.run)

    b = sub.add_parser("backfill", help="write translations into build/data")
    b.add_argument("--src", required=True, help="original data/ directory")
    b.add_argument("--batches", required=True, help="batches directory")
    b.add_argument("--out", required=True, help="output data/ directory")
    b.add_argument("--keep-keys",
                   help="extra plugin identifier keys to keep untranslated, "
                        "comma-separated")
    b.add_argument("--patch-tables",
                   help="project patch tables JSON (script_operands, "
                        "plugin_scope)")
    b.add_argument("--dry-run", action="store_true",
                   help="report what would change, write nothing")
    b.set_defaults(func=backfill.run)

    i = sub.add_parser("init", help="write a kotoba.toml project config")
    i.add_argument("--config", default="kotoba.toml")
    i.set_defaults(func=flow.init_run)

    r = sub.add_parser("run", help="run the whole pipeline from kotoba.toml")
    r.add_argument("--config", default="kotoba.toml")
    r.add_argument("--dry-run", action="store_true",
                   help="backfill reports changes without writing")
    r.set_defaults(func=flow.run_pipeline)

    f = sub.add_parser("font-subset", help="subset fonts to used glyphs")
    f.add_argument("--batches", required=True)
    f.add_argument("--out-dir", required=True)
    f.add_argument("--font", action="append",
                   help="font file to subset (repeatable)")
    f.add_argument("--extra-chars", help="file with extra characters to keep")
    f.set_defaults(func=font_subset.run)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
