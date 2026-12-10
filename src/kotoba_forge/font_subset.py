"""font-subset: shrink a font to only the glyphs the translation uses."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys

from . import align
from .errors import EXIT_FINDINGS
from .paths import guard_not_inputs

INSTALL_HINT = ('install it with: pip install "kotoba-forge[fonts]" '
                "(or: pip install fonttools)")

BASE_CHARS = set("　、。・：；？！…―—「」『』（）％0123456789"
                 "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def collect_chars(batches_dir, extra_file=None):
    chars = set(BASE_CHARS)
    _, zhs = align.list_batches(batches_dir)
    for name in zhs:
        batch = align.read_batch(os.path.join(batches_dir, name))
        for e in batch if isinstance(batch, list) else []:
            if isinstance(e, dict) and isinstance(e.get("zh"), str):
                chars.update(e["zh"])
    if extra_file:
        with open(extra_file, encoding="utf-8-sig") as f:
            chars.update(f.read())
    return "".join(sorted(chars))


def fonttools_available():
    return importlib.util.find_spec("fontTools") is not None


def output_paths(out_dir, fonts):
    """Every file font-subset writes: charset.txt plus one per font."""
    return [os.path.join(out_dir, "charset.txt")] + [
        os.path.join(out_dir, os.path.basename(f)) for f in fonts or ()]


def guard(args):
    """Refuse, before writing, if an output would overwrite an input
    font or the --extra-chars file. Raises paths.UnsafeOutputError."""
    inputs = list(args.font or ()) + (
        [args.extra_chars] if args.extra_chars else [])
    guard_not_inputs(output_paths(args.out_dir, args.font), inputs)


def run(args):
    guard(args)
    chars = collect_chars(args.batches, args.extra_chars)
    os.makedirs(args.out_dir, exist_ok=True)
    charset_path = os.path.join(args.out_dir, "charset.txt")
    with open(charset_path, "w", encoding="utf-8") as f:
        f.write(chars)
    print(f"charset: {len(chars)} chars -> {charset_path}")
    if not args.font:
        print("no --font given; charset only")
        return 0
    if not fonttools_available():
        print("font-subset: fontTools is not installed for this Python; "
              f"{INSTALL_HINT}. charset.txt was written.", file=sys.stderr)
        return EXIT_FINDINGS
    for font in args.font:
        name = os.path.basename(font)
        out = os.path.join(args.out_dir, name)
        tmp = out + ".kotoba-tmp"
        # The charset goes in through a file: a long --text= argument can
        # exceed the Windows command-line limit.
        cmd = [sys.executable, "-m", "fontTools.subset", font,
               "--text-file=" + charset_path, "--output-file=" + tmp,
               "--layout-features=*"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(tmp):
            if os.path.exists(tmp):
                os.remove(tmp)
            detail = (r.stderr or r.stdout or "").strip().splitlines()
            print(f"font-subset: fontTools failed for {name}: "
                  f"{detail[-1][:300] if detail else 'no output file'}",
                  file=sys.stderr)
            return EXIT_FINDINGS
        os.replace(tmp, out)
        print(f"subset: {name} {os.path.getsize(font)} -> "
              f"{os.path.getsize(out)} bytes")
    return 0
