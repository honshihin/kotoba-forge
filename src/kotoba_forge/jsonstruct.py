"""Structure comparison for JSON values that may nest JSON in strings.

Plugin parameters (plugins.js and MZ 357 arguments) often hold JSON
text inside a string ("struct" and "array" parameters). Backfill may
change leaf strings only; everything else must stay as it was after
parsing. Byte-level formatting is not compared.
"""
from __future__ import annotations

import json

MAX_DEPTH = 8


class StructureError(ValueError):
    pass


def as_container(s, depth=0):
    """Parse ``s`` as a JSON object/array, or return None."""
    if depth >= MAX_DEPTH or not isinstance(s, str):
        return None
    t = s.strip()
    if t[:1] not in ("[", "{"):
        return None
    try:
        v = json.loads(t)
    except ValueError:
        return None
    return v if isinstance(v, (dict, list)) else None


def diff_leaves(a, b, path=(), depth=0):
    """Return the paths of leaf strings that differ between ``a`` and
    ``b``. Raise StructureError if anything other than a leaf string
    differs: key sets or order, list lengths, types, numbers, booleans,
    or a JSON-in-string that stopped (or started) parsing."""
    if isinstance(a, str) and isinstance(b, str):
        sa, sb = as_container(a, depth), as_container(b, depth)
        if sa is not None or sb is not None:
            if sa is None or sb is None:
                raise StructureError(
                    f"{_fmt(path)}: nested JSON appeared or disappeared")
            return diff_leaves(sa, sb, path + ("$json",), depth + 1)
        return [path] if a != b else []
    if type(a) is not type(b):
        raise StructureError(f"{_fmt(path)}: type changed")
    if isinstance(a, dict):
        if list(a.keys()) != list(b.keys()):
            raise StructureError(f"{_fmt(path)}: keys changed")
        out = []
        for k in a:
            out += diff_leaves(a[k], b[k], path + (k,), depth)
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            raise StructureError(f"{_fmt(path)}: list length changed")
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff_leaves(x, y, path + (i,), depth)
        return out
    if a != b:
        raise StructureError(f"{_fmt(path)}: value changed")
    return []


def _fmt(path):
    return "/" + "/".join(str(p) for p in path)
