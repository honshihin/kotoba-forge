"""Shared traversal of RPG Maker MV/MZ data files.

extract and backfill MUST walk a project in exactly the same way, or
strings get extracted that are never filled back (or vice versa).
Both commands therefore share this single walker: a callback receives
(text, location) and returns the replacement text, or None to keep it.
"""
from __future__ import annotations

import json
import re

from .jsonstruct import as_container

# Plugin-command (357) parameter keys whose values are identifiers the
# engine matches against event names / labels at runtime. Translating
# them breaks the game, so backfill keeps the source text for these.
DEFAULT_KEEP_KEYS = {
    "SrcEventIdOrName", "BulletSrcEventIdOrName", "TargetEventIdOrName",
    "ElementName", "ElementNames", "OpacityTargetEventNames",
    "balloonId", "label", "labelName", "labelEndName",
}

DB_FIELDS = ("name", "description", "message1", "message2", "message3",
             "message4", "nickname", "profile")
# NOTE: the database "note" field is deliberately NOT walked. It holds
# developer memos and <tag> metadata, not player-visible text.


def walk_value(value, loc, fn, path=(), changed=None, depth=0):
    """Walk one plugin parameter value and return the (possibly new)
    value. Strings that hold a JSON object/array are parsed and walked
    leaf by leaf, then re-serialised only if a leaf changed; plain
    strings go to ``fn(text, loc)``. ``loc`` grows with ``.key`` and
    ``[i]``; ``path`` is the same position as a tuple (``"$json"`` marks
    a descent into a JSON string) and, when ``changed`` is a list, the
    path of every replaced leaf is appended to it."""
    if isinstance(value, str):
        sub = as_container(value, depth)
        if sub is not None:
            new = walk_value(sub, loc, fn, path + ("$json",), changed,
                             depth + 1)
            if new != sub:
                return json.dumps(new, ensure_ascii=False,
                                  separators=(",", ":"))
            return value
        r = fn(value, loc)
        if r is None or r == value:
            return value
        if changed is not None:
            changed.append(path)
        return r
    if isinstance(value, dict):
        return {k: walk_value(v, f"{loc}.{k}", fn, path + (k,), changed, depth)
                for k, v in value.items()}
    if isinstance(value, list):
        return [walk_value(v, f"{loc}[{i}]", fn, path + (i,), changed, depth)
                for i, v in enumerate(value)]
    return value


_INDEX_TAIL = re.compile(r"(\[\d+\])+$")


def leaf_key(loc):
    """The parameter key that owns a plugin slot location, at any
    nesting depth: ``...:plugin.Targets[0].label`` -> ``label``,
    ``...:plugin.ElementNames[2]`` -> ``ElementNames``. None for
    non-plugin locations."""
    if ":plugin." not in loc:
        return None
    tail = _INDEX_TAIL.sub("", loc.rsplit(":plugin.", 1)[1])
    return tail.rsplit(".", 1)[-1]


def process_plugin_entry(obj, fn, changed=None):
    """Walk the parameters of one plugins.js entry (a dict with name /
    parameters). Returns a new dict if anything changed, else ``obj``.
    Locations are ``plugins.js:<name>:plugin.<key>...``. The editor-only
    ``description`` is not walked."""
    params = obj.get("parameters")
    if not isinstance(params, dict):
        return obj
    name = obj.get("name", "?")
    newp = {k: walk_value(v, f"plugins.js:{name}:plugin.{k}", fn, (k,),
                          changed)
            for k, v in params.items()}
    if newp == params:
        return obj
    new = dict(obj)
    new["parameters"] = newp
    return new


def is_plugin_slot(loc):
    """Plugin parameter slots: MZ 357 arguments, MV 356 argument tails
    and js/plugins.js parameters."""
    return ":plugin." in loc or loc.endswith(":pluginmv")


def process_commands(cmds, loc, fn):
    for c in cmds or []:
        if not isinstance(c, dict):
            continue
        code = c.get("code")
        p = c.get("parameters") or []
        if code in (401, 405) and p and isinstance(p[0], str):
            p[0] = fn(p[0], loc) or p[0]
        elif code == 101 and len(p) >= 5 and isinstance(p[4], str):
            p[4] = fn(p[4], loc + ":namebox") or p[4]
        elif code == 102 and p and isinstance(p[0], list):
            p[0] = [(fn(x, loc + ":choice") or x) if isinstance(x, str) else x
                    for x in p[0]]
        elif code == 402 and len(p) >= 2 and isinstance(p[1], str):
            p[1] = fn(p[1], loc + ":choicebranch") or p[1]
        elif code == 356 and p and isinstance(p[0], str):
            # MV plugin command: one string "CommandName arg arg ...".
            # The first token is the command identifier and is never
            # touched; only the argument tail is walked as one slot.
            head, sep, tail = p[0].partition(" ")
            if sep and tail:
                new_tail = fn(tail, loc + ":pluginmv")
                if new_tail:
                    p[0] = head + " " + new_tail
        elif code == 122 and len(p) >= 5 and isinstance(p[4], str):
            # "Control Variables" script operand. Never extracted; the
            # backfill patch layer rewrites it from the patch tables.
            p[4] = fn(p[4], loc + ":script122") or p[4]
        elif code == 357 and len(p) >= 4 and isinstance(p[3], dict):
            # MZ plugin command arguments. Struct/array arguments are
            # JSON text; walk_value descends into them leaf by leaf.
            p[3] = walk_value(p[3], loc + ":plugin", fn)
        elif code in (320, 324, 325) and len(p) >= 2 and isinstance(p[1], str):
            p[1] = fn(p[1], loc + ":rename") or p[1]


# Files whose "name" is an editor-side identifier plugins may look up
# by exact string (e.g. <action:Name> notes resolving to a common
# event), not player-visible text. Translating it silently breaks
# those lookups, so it is never walked. Other DB_FIELDS still are.
NAME_IS_IDENTIFIER_FILES = frozenset({"commonevents.json"})


def process_db(obj, fname, fn):
    if not isinstance(obj, dict):
        return
    for k in DB_FIELDS:
        if k == "name" and fname.lower() in NAME_IS_IDENTIFIER_FILES:
            continue
        v = obj.get(k)
        if isinstance(v, str):
            obj[k] = fn(v, f"{fname}:{obj.get('id')}.{k}") or v


# Standard MV/MZ data files. Anything else in data/ (plugin data, tool
# output) is not walked: its strings may be keys or identifiers.
DATABASE_FILES = frozenset(n.lower() for n in (
    "Actors.json", "Classes.json", "Skills.json", "Items.json",
    "Weapons.json", "Armors.json", "Enemies.json", "Troops.json",
    "States.json", "Animations.json", "Tilesets.json", "CommonEvents.json",
    "MapInfos.json"))
_MAP_FILE = re.compile(r"^map\d{3}\.json$", re.IGNORECASE)

# System.json: only these player-visible text fields are walked. Switch
# and variable names, audio/image file names and editor settings are not.
SYSTEM_STRINGS = ("gameTitle", "currencyUnit")
SYSTEM_STRING_LISTS = ("elements", "skillTypes", "weaponTypes", "armorTypes",
                       "equipTypes")


def classify_data_file(fname):
    """'system', 'map', 'database', or None for a non-standard file."""
    low = fname.lower()
    if low == "system.json":
        return "system"
    if _MAP_FILE.match(low):
        return "map"
    if low in DATABASE_FILES:
        return "database"
    return None


def process_system(data, fname, fn):
    if not isinstance(data, dict):
        return data
    for k in SYSTEM_STRINGS:
        if isinstance(data.get(k), str):
            data[k] = fn(data[k], f"{fname}:{k}") or data[k]
    for k in SYSTEM_STRING_LISTS:
        v = data.get(k)
        if isinstance(v, list):
            data[k] = [(fn(x, f"{fname}:{k}[{i}]") or x)
                       if isinstance(x, str) else x for i, x in enumerate(v)]

    def leaves(o, loc):
        if isinstance(o, str):
            return fn(o, loc) or o
        if isinstance(o, list):
            return [leaves(x, f"{loc}[{i}]") for i, x in enumerate(o)]
        if isinstance(o, dict):
            return {k: leaves(x, f"{loc}.{k}") for k, x in o.items()}
        return o
    if isinstance(data.get("terms"), dict):
        data["terms"] = leaves(data["terms"], f"{fname}:terms")
    return data


def process_data(data, fname, fn):
    """Walk one parsed data/*.json value. fn may mutate via return value.
    Non-standard files are returned untouched (see classify_data_file)."""
    kind = classify_data_file(fname)
    if kind == "system":
        return process_system(data, fname, fn)
    if kind == "map" and isinstance(data, dict):
        for ev in data.get("events") or []:
            if not isinstance(ev, dict):
                continue
            for pi, page in enumerate(ev.get("pages") or []):
                if isinstance(page, dict):
                    process_commands(page.get("list"),
                                     f"{fname}:ev{ev.get('id')}p{pi}", fn)
        if isinstance(data.get("displayName"), str):
            data["displayName"] = fn(data["displayName"],
                                     f"{fname}:displayName") or data["displayName"]
        return data
    if kind == "database" and isinstance(data, list):
        for obj in data:
            if not isinstance(obj, dict):
                continue
            if "list" in obj:
                process_commands(obj.get("list"), f"{fname}:{obj.get('id')}", fn)
            if "pages" in obj:
                for page in obj.get("pages") or []:
                    if isinstance(page, dict):
                        process_commands(page.get("list"),
                                         f"{fname}:{obj.get('id')}", fn)
            process_db(obj, fname, fn)
        return data
    return data
