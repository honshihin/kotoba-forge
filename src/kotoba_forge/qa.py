"""qa: mechanical checks over source/translation batch pairs.

Checks (from hard-won practice):
  1. id alignment between source and translation batches
  2. empty translations
  3. control-code multiset conservation (\\V[n], \\C[n], \\I[n], \\G,
     \\{, \\}, and literal \\n line-break markers)
  4. U+FFFD replacement characters (encoding damage)
  5. residual kana in the translation (with exemptions)
  6. length anomalies (warning only)
  7. glossary drift: a locked source term whose locked translation
     does not appear in the translated string (warning only)
  8. instruction contamination: translation text copied from a review
     report / instruction file instead of translated (error, opt-in
     via --contamination-file with one forbidden phrase per line)
  9. estimated line width overflow (warning only)
Exit code 1 when any error-level finding exists.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter

CODE_RE = re.compile(r"\\[A-Za-z]+\[[^\]]*\]|\\[{}]|\\n(?![\[(])")
KANA_RE = re.compile(r"[぀-ヿ]")
FFFD = "�"


def control_codes(s):
    return Counter(CODE_RE.findall(s or ""))


def est_width(s):
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in (s or ""))


def load_pairs(src_dir, zh_dir):
    pairs = []
    for fname in sorted(os.listdir(src_dir)):
        if not fname.endswith(".json") or "-zh" in fname:
            continue
        zh_path = os.path.join(zh_dir, fname.replace(".json", "-zh.json"))
        if not os.path.exists(zh_path):
            pairs.append((fname, json.load(open(
                os.path.join(src_dir, fname), encoding="utf-8")), None))
            continue
        pairs.append((fname,
                      json.load(open(os.path.join(src_dir, fname),
                                     encoding="utf-8")),
                      json.load(open(zh_path, encoding="utf-8"))))
    return pairs


def load_glossary(path):
    terms = []
    if not path:
        return terms
    for line in open(path, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and cells[1] \
                and cells[0] not in ("原文", "Source") and "---" not in cells[0]:
            terms.append((cells[0], cells[1]))
    return terms


def check_pairs(pairs, glossary=(), contamination=(), max_width=104):
    errors, warnings = [], []
    for fname, src, zh in pairs:
        if zh is None:
            errors.append(f"{fname}: missing translation file")
            continue
        src_ids = [e["id"] for e in src]
        zh_by_id = {e["id"]: e for e in zh}
        if src_ids != [e["id"] for e in zh]:
            errors.append(f"{fname}: id misalignment "
                          f"(src {len(src_ids)} vs zh {len(zh)})")
        for e in src:
            z = zh_by_id.get(e["id"])
            if z is None:
                continue
            jp, txt = e.get("jp", ""), z.get("zh", "")
            tag = f"{fname} {e['id']}"
            if not txt.strip():
                errors.append(f"{tag}: empty translation")
                continue
            if control_codes(jp) != control_codes(txt):
                errors.append(f"{tag}: control codes differ "
                              f"{dict(control_codes(jp))} -> "
                              f"{dict(control_codes(txt))}")
            if FFFD in txt:
                errors.append(f"{tag}: contains U+FFFD")
            kana = KANA_RE.findall(txt)
            if kana and "plugin." not in (e.get("first_ref") or ""):
                errors.append(f"{tag}: residual kana {''.join(kana[:8])}")
            for phrase in contamination:
                if phrase and phrase in txt and phrase not in jp:
                    errors.append(f"{tag}: possible instruction "
                                  f"contamination: {phrase[:40]}")
            if len(jp) >= 20 and not (0.2 <= len(txt) / max(len(jp), 1) <= 3.0):
                warnings.append(f"{tag}: length anomaly "
                                f"jp {len(jp)} -> zh {len(txt)}")
            for term_jp, term_zh in glossary:
                if term_jp in jp and term_zh not in txt:
                    warnings.append(f"{tag}: glossary drift, "
                                    f"{term_jp} should be {term_zh}")
            for line in re.split(r"\\n|\n", txt):
                if est_width(line) > max_width:
                    warnings.append(f"{tag}: line may overflow "
                                    f"(est. width {est_width(line)})")
                    break
    return errors, warnings


def run(args):
    pairs = load_pairs(args.src_dir, args.zh_dir)
    contamination = []
    if args.contamination_file:
        contamination = [ln.strip() for ln in open(
            args.contamination_file, encoding="utf-8") if ln.strip()]
    errors, warnings = check_pairs(
        pairs, glossary=load_glossary(args.glossary),
        contamination=contamination, max_width=args.max_width)
    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print(f"qa: {len(errors)} errors, {len(warnings)} warnings, "
          f"{len(pairs)} batch files")
    return 1 if errors else 0
