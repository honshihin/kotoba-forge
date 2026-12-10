"""remap: carry translations over to freshly chunked batches (KF-208).

T ids are positions in one extraction, so they shift when the game
changes. remap ignores ids and matches on the exact source text each
translation entry records in its own "jp" field:

    kotoba remap --old work/batches --new work/batches-new --out work/batches-remapped

* Old translation entries without "jp" cannot be matched safely; the
  whole run is refused (exit 1) and nothing is written.
* Matching is exact; there is no fuzzy matching.
* The output gets a copy of every new source batch plus a matching
  ``-zh`` file. New texts get an empty "zh" so QA lists them.
  Translations whose text no longer exists are listed in
  ``remap-dropped.json`` next to the batches.
* The output directory must be separate from --old and --new and must
  not already contain batch files.
"""
from __future__ import annotations

import json
import os

from . import align
from .errors import EXIT_FINDINGS
from .paths import UnsafeOutputError, paths_overlap


def collect_translations(old_dir):
    """{jp: entry} from every old -zh file. Returns (table, problems)
    where problems lists entries that make the run unsafe."""
    table, conflicts, problems = {}, 0, []
    _, zhs = align.list_batches(old_dir)
    for name in zhs:
        zh = align.read_batch(os.path.join(old_dir, name))
        if not isinstance(zh, list):
            problems.append(f"{name}: not a list")
            continue
        for i, z in enumerate(zh):
            if not isinstance(z, dict):
                problems.append(f"{name} #{i}: not an object")
                continue
            if not isinstance(z.get("jp"), str):
                problems.append(f"{name} {z.get('id', '#' + str(i))}: no \"jp\"")
                continue
            t = z.get("zh")
            if not isinstance(t, str) or not t.strip():
                continue
            prev = table.get(z["jp"])
            if prev is not None and prev.get("zh") != t:
                conflicts += 1
                continue
            table[z["jp"]] = z
    return table, conflicts, problems


def remap_batches(old, new, out):
    """Carry translations from ``old`` to the batches in ``new`` and
    write them to ``out``. Returns a dict with ``refused`` (problems;
    nothing written) or ``carried``/``fresh``/``dropped``/
    ``conflicts``/``no_batches``. Raises UnsafeOutputError when
    ``out`` overlaps the inputs or already holds batch files."""
    for label, other in (("--old", old), ("--new", new)):
        if paths_overlap(out, other):
            raise UnsafeOutputError(
                f"refusing to write: --out overlaps {label}.\n"
                f"  --out: {out}\n  {label}: {other}\n"
                "  Nothing was written. Use a separate, empty directory.")
    existing = [n for n in (os.listdir(out) if os.path.isdir(out) else [])
                if align.SRC_RE.match(n) or align.ZH_RE.match(n)]
    if existing:
        raise UnsafeOutputError(
            f"refusing to write: {out} already contains batch files "
            f"({', '.join(existing[:3])}{' ...' if len(existing) > 3 else ''}).\n"
            "  Nothing was written. Use a separate, empty directory.")

    table, conflicts, problems = collect_translations(old)
    if problems:
        return {"refused": problems}

    srcs, _ = align.list_batches(new)
    if not srcs:
        return {"no_batches": True}
    carried, fresh, used = 0, 0, set()
    outputs = []
    for name in srcs:
        src = align.read_batch(os.path.join(new, name))
        zh = []
        for e in src:
            hit = table.get(e.get("jp")) if isinstance(e, dict) else None
            entry = dict(e)
            if hit is not None:
                entry["zh"] = hit["zh"]
                if isinstance(hit.get("note"), str):
                    entry["note"] = hit["note"]
                carried += 1
                used.add(e["jp"])
            else:
                entry["zh"] = ""
                fresh += 1
            zh.append(entry)
        outputs.append((name, src, zh))
    dropped = [{"jp": jp, "zh": z["zh"]} for jp, z in table.items()
               if jp not in used]

    os.makedirs(out, exist_ok=True)
    for name, src, zh in outputs:
        for fname, data in ((name, src), (align.zh_name(name), zh)):
            with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
    if dropped:
        with open(os.path.join(out, "remap-dropped.json"), "w",
                  encoding="utf-8") as f:
            json.dump(dropped, f, ensure_ascii=False, indent=1)
    return {"carried": carried, "fresh": fresh, "dropped": len(dropped),
            "conflicts": conflicts}


def run(args):
    old, new, out = args.old, args.new, args.out
    r = remap_batches(old, new, out)
    if "refused" in r:
        problems = r["refused"]
        print(f"remap refused: {len(problems)} old translation entries "
              "cannot be matched safely (they do not record their source "
              "text). Nothing was written.")
        for p in problems[:20]:
            print(f"  {p}")
        if len(problems) > 20:
            print(f"  ... {len(problems) - 20} more")
        return EXIT_FINDINGS
    if r.get("no_batches"):
        print(f"remap: no batch-NNN.json files in {new}")
        return EXIT_FINDINGS
    print(f"carried over: {r['carried']}")
    print(f"new, untranslated: {r['fresh']}")
    print(f"dropped (text no longer in the game): {r['dropped']}"
          + (" -> remap-dropped.json" if r["dropped"] else ""))
    if r["conflicts"]:
        print(f"conflicting old translations ignored (first one kept): "
              f"{r['conflicts']}")
    print(f"written: {out}")
    return 0
