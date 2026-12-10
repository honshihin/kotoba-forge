"""Batch alignment shared by qa, backfill and remap (KF-206).

A translation entry is accepted only if it names a known source id AND
repeats that entry's source text in "jp". Order does not matter.
Problem codes (also used in QA output):

QA-001 error  source batch has no translation file
QA-002 error  translation file has no source batch
QA-003 error  malformed batch or entry (not a list / object, id or text
              not a string)
QA-004 error  duplicate id
QA-005 error  translation entry with an unknown id
QA-006 error  translation entry without "jp" (cannot verify it still
              belongs to this source text)
QA-007 error  translation "jp" differs from the source batch (stale)
QA-008 error  source entry missing from the translation file
QA-009 info   entries are in a different order (harmless)
QA-010 error  empty translation
"""
from __future__ import annotations

import json
import os
import re

from .errors import InputDataError

SRC_RE = re.compile(r"^batch-(\d+)\.json$")
ZH_RE = re.compile(r"^batch-(\d+)-zh\.json$")

REJECTED = ("QA-003", "QA-004", "QA-005", "QA-006", "QA-007")


class Problem:
    __slots__ = ("code", "level", "id", "message")

    def __init__(self, code, level, id_, message):
        self.code, self.level, self.id, self.message = code, level, id_, message

    def __repr__(self):
        return f"Problem({self.code}, {self.id!r}, {self.message!r})"


class Alignment:
    def __init__(self):
        self.pairs = []          # [(src entry, zh entry)] accepted
        self.problems = []       # [Problem]
        self.rejected = 0        # translation entries refused
        self.untranslated = 0    # source entries with no usable text


def list_batches(batches_dir):
    """Return (source files, translation files) by strict name match."""
    names = sorted(os.listdir(batches_dir)) if os.path.isdir(batches_dir) else []
    return ([n for n in names if SRC_RE.match(n)],
            [n for n in names if ZH_RE.match(n)])


def zh_name(src_name):
    return src_name[:-len(".json")] + "-zh.json"


def src_name(zh_name_):
    return zh_name_[:-len("-zh.json")] + ".json"


def read_batch(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (UnicodeDecodeError, ValueError) as e:
        raise InputDataError(
            f"cannot parse batch {os.path.basename(path)}: {e}") from e


def _is_entry(e):
    return isinstance(e, dict) and isinstance(e.get("id"), str)


def align(src, zh):
    """Align one source batch with its translation batch."""
    res = Alignment()
    p = res.problems.append
    if not isinstance(src, list):
        p(Problem("QA-003", "error", None, "source batch is not a list"))
        return res
    by_id, dup_src, src_order = {}, set(), []
    for e in src:
        if not _is_entry(e) or not isinstance(e.get("jp"), str):
            p(Problem("QA-003", "error", e.get("id") if isinstance(e, dict)
                      else None, "malformed source entry"))
            continue
        if e["id"] in by_id:
            dup_src.add(e["id"])
        by_id[e["id"]] = e
        src_order.append(e["id"])
    for i in sorted(dup_src):
        p(Problem("QA-004", "error", i, "duplicate id in source batch"))
        del by_id[i]
    if not isinstance(zh, list):
        p(Problem("QA-003", "error", None, "translation batch is not a list"))
        res.untranslated = len(by_id)
        return res

    counts = {}
    for z in zh:
        if _is_entry(z):
            counts[z["id"]] = counts.get(z["id"], 0) + 1
    seen, dup_reported, zh_order = set(), set(), []
    for z in zh:
        if not _is_entry(z):
            p(Problem("QA-003", "error", z.get("id") if isinstance(z, dict)
                      else None, "malformed translation entry (no string id)"))
            res.rejected += 1
            continue
        i = z["id"]
        if counts[i] > 1:
            if i not in dup_reported:
                p(Problem("QA-004", "error", i,
                          f"id appears {counts[i]} times in the translation"))
            dup_reported.add(i)
            res.rejected += 1
            continue
        s = by_id.get(i)
        if s is None:
            p(Problem("QA-005", "error", i,
                      "unknown id (not in the source batch)"))
            res.rejected += 1
            continue
        if not isinstance(z.get("jp"), str):
            p(Problem("QA-006", "error", i,
                      'translation entry has no "jp"; it cannot be checked '
                      "against the source text (add jp, or use kotoba remap)"))
            res.rejected += 1
            continue
        if z["jp"] != s["jp"]:
            p(Problem("QA-007", "error", i,
                      'stale entry: "jp" differs from the source batch '
                      "(the game text changed; use kotoba remap)"))
            res.rejected += 1
            continue
        if "zh" in z and not isinstance(z["zh"], str):
            p(Problem("QA-003", "error", i,
                      f'"zh" must be a string, got {type(z["zh"]).__name__}'))
            res.rejected += 1
            continue
        seen.add(i)
        zh_order.append(i)
        res.pairs.append((s, z))
    for i in src_order:
        if i in by_id and i not in seen:
            p(Problem("QA-008", "error", i,
                      "source entry missing from the translation file"))
            res.untranslated += 1
    kept = set(zh_order)
    if zh_order != [i for i in src_order if i in kept]:
        p(Problem("QA-009", "info", None,
                  "entries are in a different order than the source batch "
                  "(harmless: entries are matched by id)"))
    return res


def load_dictionary(batches_dir):
    """{source text: translation} from every aligned, non-empty entry.

    Returns (dictionary, stats) with stats keys ``aligned`` (entries
    used), ``skipped`` (translation entries refused, see REJECTED, plus
    entries of a translation file without a source batch) and
    ``untranslated`` (source entries without usable text)."""
    d = {}
    stats = {"aligned": 0, "skipped": 0, "untranslated": 0}
    srcs, zhs = list_batches(batches_dir)
    for zname in zhs:
        sname = src_name(zname)
        zh = read_batch(os.path.join(batches_dir, zname))
        if sname not in srcs:
            stats["skipped"] += len(zh) if isinstance(zh, list) else 1
            continue
        src = read_batch(os.path.join(batches_dir, sname))
        res = align(src, zh)
        stats["skipped"] += res.rejected
        stats["untranslated"] += res.untranslated
        for s, z in res.pairs:
            t = z.get("zh") or ""
            if t.strip():
                d[s["jp"]] = t
                stats["aligned"] += 1
            else:
                stats["untranslated"] += 1
    for sname in srcs:
        if zh_name(sname) not in zhs:
            src = read_batch(os.path.join(batches_dir, sname))
            stats["untranslated"] += len(src) if isinstance(src, list) else 0
    return d, stats
