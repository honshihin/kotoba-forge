"""qa: mechanical checks over source/translation batch pairs.

Alignment problems QA-001..QA-010 come from align.py (shared with
backfill, so QA and backfill agree on what is usable). Content checks:

QA-011 error  control codes differ (see control_codes below)
QA-012 error  U+FFFD replacement character (encoding damage)
QA-013 error  residual kana in the translation (plugin entries exempt)
QA-014 error  instruction contamination (opt-in --contamination-file)
QA-015 error  the source is JSON text and the translation changed its
              structure
QA-101 warn   length anomaly
QA-102 warn   glossary drift: a locked term's translation is missing
QA-103 warn   estimated line width overflow

Exit code 1 when any error-level finding exists.

Control codes: RPG Maker parses an escape as a backslash followed by
one of ``$ . | ^ ! > < { } \\`` or by a run of letters (case does not
matter) with an optional ``[...]`` parameter. QA tokenises text the
same way, so ``\\\\V[1]`` is an escaped backslash followed by plain
"V[1]", ``\\c[2]`` equals ``\\C[2]``, and ``\\C[2]`` vs ``\\C[3]`` is a
difference. MZ's default codes are listed in KNOWN_CODES. Codes added
by plugins are not in that table; letter codes with a ``[...]``
parameter are still compared generically by name and parameter, but
any other plugin syntax is not understood.
"""
from __future__ import annotations

import os
import re
from collections import Counter

from . import align
from .jsonstruct import StructureError, as_container, diff_leaves

SYMBOL_CODES = frozenset("$.|^!><{}\\")
KNOWN_CODES = frozenset({"V", "N", "P", "C", "I", "PX", "PY", "FS", "G"}
                        | {"\\" + c for c in SYMBOL_CODES})
_LETTERS = re.compile(r"[A-Za-z]+")
_PARAM = re.compile(r"\[[^\]\r\n]*\]")

# Hiragana and katakana, full- and half-width, except the katakana
# middle dot U+30FB (normal punctuation in Chinese transliterations).
KANA_RE = re.compile("[\u3041-\u30fa\u30fc-\u30ff\uff66-\uff9f]")
FFFD = "\ufffd"


def code_spans(s):
    """Control-code tokens of ``s`` as (start, end, normalised token).

    This is the tokeniser QA uses. The UI highlights these spans, so the
    display and the check cannot disagree. A lone backslash is "\\"."""
    out = []
    s = s or ""
    i, n = 0, len(s)
    while i < n:
        if s[i] != "\\":
            i += 1
            continue
        nxt = s[i + 1] if i + 1 < n else ""
        if nxt in SYMBOL_CODES and nxt:
            out.append((i, i + 2, "\\" + nxt))
            i += 2
            continue
        m = _LETTERS.match(s, i + 1)
        if m:
            j = m.end()
            p = _PARAM.match(s, j)
            param = p.group() if p else ""
            out.append((i, j + len(param), "\\" + m.group().upper() + param))
            i = j + len(param)
            continue
        out.append((i, i + 1, "\\"))  # lone backslash
        i += 1
    return out


def control_codes(s):
    """Multiset of control-code tokens, e.g. {'\\V[1]': 1, '\\G': 1}."""
    return Counter(t for _a, _b, t in code_spans(s))


def est_width(s):
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in (s or ""))


def load_pairs(src_dir, zh_dir):
    """[(batch name, source entries or None, translation or None)].

    Only ``batch-NNN.json`` / ``batch-NNN-zh.json`` are read. A missing
    translation file gives ``zh=None``; a translation file without a
    source batch gives ``src=None``. Unreadable JSON raises
    errors.InputDataError."""
    srcs, _ = align.list_batches(src_dir)
    _, zhs = align.list_batches(zh_dir)
    pairs = []
    for s in srcs:
        z = align.zh_name(s)
        src = align.read_batch(os.path.join(src_dir, s))
        zh = align.read_batch(os.path.join(zh_dir, z)) if z in zhs else None
        pairs.append((s, src, zh))
    for z in zhs:
        if align.src_name(z) not in srcs:
            pairs.append((z, None, align.read_batch(os.path.join(zh_dir, z))))
    return pairs


def load_glossary(path):
    terms = []
    if not path:
        return terms
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] and cells[1] \
                    and cells[0] not in ("原文", "Source") \
                    and "---" not in cells[0]:
                terms.append((cells[0], cells[1]))
    return terms


def findings(pairs, glossary=(), contamination=(), max_width=104):
    """Every finding as (level, code, where, message)."""
    out = []
    add = out.append
    for fname, src, zh in pairs:
        if src is None:
            add(("error", "QA-002", fname,
                 "translation file has no source batch"))
            continue
        if zh is None:
            add(("error", "QA-001", fname, "missing translation file"))
            continue
        res = align.align(src, zh)
        for p in res.problems:
            where = f"{fname} {p.id}" if p.id else fname
            add((p.level, p.code, where, p.message))
        for e, z in res.pairs:
            jp, txt = e["jp"], z.get("zh") or ""
            tag = f"{fname} {e['id']}"
            if not txt.strip():
                add(("error", "QA-010", tag, "empty translation"))
                continue
            a, b = control_codes(jp), control_codes(txt)
            if a != b:
                miss, extra = a - b, b - a
                add(("error", "QA-011", tag, "control codes differ: "
                     f"missing {dict(miss) or '{}'}, extra {dict(extra) or '{}'}"))
            if FFFD in txt:
                add(("error", "QA-012", tag, "contains U+FFFD"))
            kana = KANA_RE.findall(txt)
            if kana and e.get("kind") != "plugin" \
                    and ":plugin" not in (e.get("first_ref") or ""):
                add(("error", "QA-013", tag,
                     f"residual kana {''.join(kana[:8])}"))
            for phrase in contamination:
                if phrase and phrase in txt and phrase not in jp:
                    add(("error", "QA-014", tag, "possible instruction "
                         f"contamination: {phrase[:40]}"))
            if as_container(jp) is not None:
                try:
                    diff_leaves(jp, txt)
                except StructureError as ex:
                    add(("error", "QA-015", tag, "source is JSON text and "
                         f"the translation changed its structure ({ex})"))
            if len(jp) >= 20 and not (0.2 <= len(txt) / max(len(jp), 1) <= 3.0):
                add(("warn", "QA-101", tag,
                     f"length anomaly jp {len(jp)} -> zh {len(txt)}"))
            for term_jp, term_zh in glossary:
                if term_jp in jp and term_zh not in txt:
                    add(("warn", "QA-102", tag,
                         f"glossary drift, {term_jp} should be {term_zh}"))
            for line in re.split(r"\\n|\n", txt):
                if est_width(line) > max_width:
                    add(("warn", "QA-103", tag, "line may overflow "
                         f"(est. width {est_width(line)})"))
                    break
    return out


def _fmt(f):
    return f"{f[1]} {f[2]}: {f[3]}"


def check_pairs(pairs, glossary=(), contamination=(), max_width=104):
    """Return (errors, warnings) as printable strings. Info-level
    findings are left out; use findings() for everything."""
    fs = findings(pairs, glossary, contamination, max_width)
    return ([_fmt(f) for f in fs if f[0] == "error"],
            [_fmt(f) for f in fs if f[0] == "warn"])


def print_findings(fs, indent=""):
    label = {"error": "ERROR", "warn": "WARN ", "info": "INFO "}
    for level in ("info", "warn", "error"):
        for f in fs:
            if f[0] == level:
                print(f"{indent}{label[level]} {_fmt(f)}")


def run(args):
    pairs = load_pairs(args.src_dir, args.zh_dir)
    contamination = []
    if args.contamination_file:
        with open(args.contamination_file, encoding="utf-8-sig") as f:
            contamination = [ln.strip() for ln in f if ln.strip()]
    fs = findings(pairs, glossary=load_glossary(args.glossary),
                  contamination=contamination, max_width=args.max_width)
    print_findings(fs)
    n_err = sum(1 for f in fs if f[0] == "error")
    n_warn = sum(1 for f in fs if f[0] == "warn")
    print(f"qa: {n_err} errors, {n_warn} warnings, {len(pairs)} batch files")
    return 1 if n_err else 0
