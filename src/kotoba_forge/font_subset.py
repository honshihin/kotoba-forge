"""font-subset: shrink a font to only the glyphs the translation uses."""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys

BASE_CHARS = set("　、。・：；？！…―—「」『』（）％0123456789"
                 "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def collect_chars(batches_dir, extra_file=None):
    chars = set(BASE_CHARS)
    for path in sorted(glob.glob(os.path.join(batches_dir, "batch-*-zh.json"))):
        for e in json.load(open(path, encoding="utf-8")):
            chars.update(e.get("zh") or "")
    if extra_file:
        chars.update(open(extra_file, encoding="utf-8").read())
    return "".join(sorted(chars))


def run(args):
    chars = collect_chars(args.batches, args.extra_chars)
    os.makedirs(args.out_dir, exist_ok=True)
    charset_path = os.path.join(args.out_dir, "charset.txt")
    with open(charset_path, "w", encoding="utf-8") as f:
        f.write(chars)
    print(f"charset: {len(chars)} chars -> {charset_path}")
    if not args.font:
        print("no --font given; charset only")
        return 0
    for font in args.font:
        name = os.path.basename(font)
        out = os.path.join(args.out_dir, name)
        cmd = [sys.executable, "-m", "fontTools.subset", font,
               "--text=" + chars, "--output-file=" + out,
               "--layout-features=*"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"fontTools failed for {name}: {r.stderr.strip()[:200]}")
            return 1
        print(f"subset: {name} {os.path.getsize(font)} -> {os.path.getsize(out)} bytes")
    return 0
