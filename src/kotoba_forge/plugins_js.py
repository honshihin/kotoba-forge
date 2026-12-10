"""Read and patch js/plugins.js without breaking it.

The editor writes one plugin per line::

    var $plugins =
    [
    {"name":"A","status":true,"description":"","parameters":{...}},
    {"name":"B",...}
    ];

Reading works line by line, so one malformed line does not hide the
other plugins. Patching follows these rules:

* Only lines whose parameters actually change are re-serialised; every
  other byte, including each line's own line ending, is kept.
* A changed line may only differ from the original in leaf strings,
  judged on the parsed structure (jsonstruct.diff_leaves). Plain
  formatting differences such as spacing are not a failure.
* After patching, the whole ``$plugins`` array is parsed again and
  compared with the original the same way. If that fails, or the
  original array does not parse as a whole, the file is not written.
"""
from __future__ import annotations

import json
import re

from .errors import InputDataError
from .jsonstruct import StructureError, diff_leaves
from .walker import process_plugin_entry

BOM = b"\xef\xbb\xbf"
_LINE = re.compile(r"[^\r\n]*(?:\r\n|\n|\r|$)")
_NAME = re.compile(r'"name"\s*:\s*"((?:[^"\\]|\\.)*)"')


class PluginLine:
    __slots__ = ("index", "obj", "name", "error")

    def __init__(self, index, obj, name, error):
        self.index, self.obj, self.name, self.error = index, obj, name, error


class PluginsFile:
    def __init__(self, raw_bytes):
        self.bom = raw_bytes.startswith(BOM)
        self.text = raw_bytes[len(BOM):].decode("utf-8") if self.bom \
            else raw_bytes.decode("utf-8")
        self.lines = [m for m in _LINE.findall(self.text) if m]
        self.entries = []
        for i, line in enumerate(self.lines):
            body = line.strip()
            if not body.startswith("{"):
                continue
            body = body[:-1] if body.endswith(",") else body
            try:
                obj = json.loads(body)
                if not isinstance(obj, dict):
                    raise ValueError("not an object")
                self.entries.append(PluginLine(i, obj, str(obj.get("name", "?")),
                                               None))
            except ValueError as e:
                m = _NAME.search(body)
                self.entries.append(PluginLine(
                    i, None, m.group(1) if m else f"line {i + 1}", str(e)))
        self.whole, self.whole_error = _parse_whole(self.text)

    @property
    def valid(self):
        return [e for e in self.entries if e.obj is not None]

    @property
    def errors(self):
        return [e for e in self.entries if e.obj is None]

    def layout_ok(self):
        """True if the line entries are exactly the parsed array."""
        return (self.whole is not None
                and [e.obj for e in self.entries] == self.whole)


def _parse_whole(text):
    m = re.search(r"\$plugins\s*=", text)
    if not m:
        return None, "no '$plugins =' assignment"
    body = text[m.end():].strip()
    if body.endswith(";"):
        body = body[:-1]
    try:
        v = json.loads(body)
    except ValueError as e:
        return None, f"$plugins array does not parse: {e}"
    if not isinstance(v, list):
        return None, "$plugins is not an array"
    return v, None


def read(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return PluginsFile(raw)
    except UnicodeDecodeError as e:
        raise InputDataError(f"cannot read js/plugins.js: {e}") from e


def extract_strings(pf, fn):
    """Feed every parameter string of every parseable plugin to fn.
    A file that is not in the one-per-line layout but parses as a whole
    is read from the parsed array instead."""
    objs = [e.obj for e in pf.valid]
    if not pf.entries and pf.whole is not None:
        objs = [o for o in pf.whole if isinstance(o, dict)]
    for obj in objs:
        process_plugin_entry(obj, fn)


def patch(pf, fn, scope=None):
    """Patch plugin parameters through ``fn``.

    Returns ``(new_bytes or None, result)`` where result has
    ``patched`` (names), ``changes`` ({name: count}), ``rt_fail`` (names
    whose patched line failed the structure check and was left alone),
    ``unparsed`` (names of lines that could not be parsed) and
    ``error`` (why the file as a whole was not written, or None).
    ``new_bytes`` is None when nothing changed or the file must not be
    written."""
    result = {"patched": [], "changes": {}, "rt_fail": [],
              "unparsed": [e.name for e in pf.errors], "error": None}
    if pf.whole is None:
        result["error"] = f"plugins.js not patched: {pf.whole_error}"
        return None, result
    if not pf.layout_ok():
        for obj in pf.whole:
            if not isinstance(obj, dict) or (
                    scope is not None and obj.get("name") not in scope):
                continue
            if process_plugin_entry(obj, fn) is not obj:
                result["error"] = ("plugins.js not patched: it is not in "
                                   "the editor's one-plugin-per-line layout")
                break
        return None, result
    lines = list(pf.lines)
    for e in pf.valid:
        if scope is not None and e.name not in scope:
            continue
        changed = []
        new = process_plugin_entry(e.obj, fn, changed)
        if new is e.obj:
            continue
        try:
            diffs = diff_leaves(e.obj.get("parameters"), new["parameters"])
            if not set(diffs) <= set(changed):
                raise StructureError("unexpected leaf change")
        except StructureError:
            result["rt_fail"].append(e.name)
            continue
        result["patched"].append(e.name)
        result["changes"][e.name] = len(diffs)
        old = lines[e.index]
        body = old.rstrip("\r\n")
        ending = old[len(body):]
        indent = body[:len(body) - len(body.lstrip())]
        comma = "," if body.rstrip().endswith(",") else ""
        lines[e.index] = (indent + json.dumps(new, ensure_ascii=False,
                                              separators=(",", ":"))
                          + comma + ending)
    if not result["patched"]:
        return None, result
    new_text = "".join(lines)
    whole, err = _parse_whole(new_text)
    try:
        if whole is None:
            raise StructureError(err)
        allowed = {pf.entries.index(e) for e in pf.valid
                   if e.name in result["patched"]}
        for d in diff_leaves(pf.whole, whole):
            if d[0] not in allowed or d[1] != "parameters":
                raise StructureError(f"unexpected change at {d}")
    except StructureError as e:
        result["error"] = f"plugins.js not patched: re-parse check failed: {e}"
        return None, result
    data = new_text.encode("utf-8")
    return (BOM + data if pf.bom else data), result
