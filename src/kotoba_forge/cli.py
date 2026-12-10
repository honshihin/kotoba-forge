"""KOTOBA FORGE command line: extract -> chunk -> qa -> backfill,
plus font-subset. Run `kotoba --help` or `python -m kotoba_forge`."""
from __future__ import annotations

import argparse
import sys

from . import (__version__, backfill, chunk, extract, flow, font_subset, qa,
               remap)
from .errors import EXIT_INTERNAL, KotobaError
from .fsio import InstallError
from .paths import EXIT_UNSAFE_OUTPUT, UnsafeOutputError


def positive_int(text):
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}")
    if v <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return v


def build_parser():
    p = argparse.ArgumentParser(
        prog="kotoba",
        description="Translate RPG Maker MV/MZ games — without breaking them. "
                    "翻，不坏。",
        epilog="exit codes: 0 ok, 1 problems found (QA errors, skipped "
               "entries, plugins.js not patched), 2 usage/config error, "
               "3 input data unreadable, 4 refused for safety (nothing "
               "written), 5 unexpected error")
    p.add_argument("--version", action="version",
                   version=f"kotoba-forge {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--debug", action="store_true",
                        help="show the full traceback on unexpected errors")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_parser(name, **kw):
        return sub.add_parser(name, parents=[common], **kw)

    e = add_parser("extract", help="extract strings from data/*.json")
    e.add_argument("--src", required=True, help="project data/ directory")
    e.add_argument("--out", required=True, help="output JSON file")
    e.add_argument("--plugins-js",
                   help="js/plugins.js path (default: auto-detect "
                        "next to the data/ directory)")
    e.set_defaults(func=extract.run)

    c = add_parser("chunk", help="split extracted entries into batches")
    c.add_argument("--extract", required=True, help="extract output JSON")
    c.add_argument("--out-dir", required=True)
    c.add_argument("--size", type=positive_int, default=250,
                   help="entries per batch (default 250)")
    c.set_defaults(func=chunk.run)

    q = add_parser("qa", help="mechanical checks on batch pairs")
    q.add_argument("--src-dir", required=True, help="source batches dir")
    q.add_argument("--zh-dir", required=True, help="translation batches dir")
    q.add_argument("--glossary", help="locked glossary (Markdown table)")
    q.add_argument("--contamination-file",
                   help="one forbidden phrase per line")
    q.add_argument("--max-width", type=int, default=104)
    q.set_defaults(func=qa.run)

    b = add_parser("backfill", help="write translations into build/data")
    b.add_argument("--src", required=True, help="original data/ directory")
    b.add_argument("--batches", required=True, help="batches directory")
    b.add_argument("--out", required=True,
                   help="build output. A path ending in data/ is the data "
                        "directory and plugins.js goes to its sibling js/; "
                        "any other path is a build root that gets data/ "
                        "and js/. Refused (exit 4) if it would land in the "
                        "source data/, js/, img/ or audio/")
    b.add_argument("--keep-keys",
                   help="extra plugin identifier keys to keep untranslated, "
                        "comma-separated")
    b.add_argument("--patch-tables",
                   help="project patch tables JSON (script_operands, "
                        "plugin_scope)")
    b.add_argument("--dry-run", action="store_true",
                   help="report what would change, write nothing")
    b.add_argument("--allow-skips", action="store_true",
                   help="exit 0 even if translation entries were skipped or "
                        "plugins.js could not be patched (path safety "
                        "checks still apply)")
    b.set_defaults(func=backfill.run)

    m = add_parser("remap", help="carry translations over to re-chunked "
                                 "batches after the game changed")
    m.add_argument("--old", required=True,
                   help="old batches directory (with -zh files)")
    m.add_argument("--new", required=True,
                   help="new batches directory (fresh chunk output)")
    m.add_argument("--out", required=True,
                   help="separate, empty output directory")
    m.set_defaults(func=remap.run)

    i = add_parser("init", help="write a kotoba.toml project config")
    i.add_argument("--config", default="kotoba.toml")
    i.set_defaults(func=flow.init_run)

    r = add_parser("run", help="run the whole pipeline from kotoba.toml")
    r.add_argument("--config", default="kotoba.toml")
    r.add_argument("--dry-run", action="store_true",
                   help="write no file at all (QA and the backfill preview still "
                        "run; font-subset is skipped)")
    r.add_argument("--allow-skips", action="store_true",
                   help="as for backfill")
    r.set_defaults(func=flow.run_pipeline)

    f = add_parser("font-subset", help="subset fonts to used glyphs")
    f.add_argument("--batches", required=True)
    f.add_argument("--out-dir", required=True,
                   help="output directory; refused (exit 4) if an output "
                        "would overwrite an input font")
    f.add_argument("--font", action="append",
                   help="font file to subset (repeatable)")
    f.add_argument("--extra-chars", help="file with extra characters to keep")
    f.set_defaults(func=font_subset.run)

    u = add_parser("ui", help="open the local web UI (127.0.0.1 only)")
    u.add_argument("--port", type=int, default=0,
                   help="port on 127.0.0.1 (default: a free port)")
    u.add_argument("--no-browser", action="store_true",
                   help="print the address instead of opening a browser")
    u.add_argument("--project", help="game folder to open right away")
    u.set_defaults(func=_run_ui)
    return p


def _run_ui(args):
    from .ui import server  # imported lazily: other commands never load it
    return server.run(args)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UnsafeOutputError as e:
        print(f"kotoba {args.cmd}: {e}", file=sys.stderr)
        return EXIT_UNSAFE_OUTPUT
    except KotobaError as e:
        print(f"kotoba {args.cmd}: error: {e}", file=sys.stderr)
        return e.exit_code
    except InstallError as e:
        print(f"kotoba {args.cmd}: error: {e}", file=sys.stderr)
        return EXIT_INTERNAL
    except Exception as e:  # noqa: BLE001 - last-resort summary
        if getattr(args, "debug", False):
            raise
        print(f"kotoba {args.cmd}: unexpected error: {type(e).__name__}: "
              f"{e}\n  Re-run with --debug for the traceback.",
              file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
