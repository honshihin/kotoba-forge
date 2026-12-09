"""Shared traversal of RPG Maker MV/MZ data files.

extract and backfill MUST walk a project in exactly the same way, or
strings get extracted that are never filled back (or vice versa).
Both commands therefore share this single walker: a callback receives
(text, location) and returns the replacement text, or None to keep it.
"""
from __future__ import annotations

# Plugin-command (357) parameter keys whose values are identifiers the
# engine matches against event names / labels at runtime. Translating
# them breaks the game, so backfill keeps the source text for these.
DEFAULT_KEEP_KEYS = {
    "SrcEventIdOrName", "BulletSrcEventIdOrName", "TargetEventIdOrName",
    "ElementName", "ElementNames", "OpacityTargetEventNames",
    "balloonId", "label", "labelName", "labelEndName",
}

DB_FIELDS = ("name", "description", "message1", "message2", "nickname", "profile")
# NOTE: the database "note" field is deliberately NOT walked. It holds
# developer memos and <tag> metadata, not player-visible text.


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
            for k in list(p[3].keys()):
                if isinstance(p[3][k], str):
                    p[3][k] = fn(p[3][k], loc + f":plugin.{k}") or p[3][k]
        elif code in (320, 324, 325) and len(p) >= 2 and isinstance(p[1], str):
            p[1] = fn(p[1], loc + ":rename") or p[1]


def process_db(obj, fname, fn):
    if not isinstance(obj, dict):
        return
    for k in DB_FIELDS:
        v = obj.get(k)
        if isinstance(v, str):
            obj[k] = fn(v, f"{fname}:{obj.get('id')}.{k}") or v


def process_data(data, fname, fn):
    """Walk one parsed data/*.json value. fn may mutate via return value."""
    if isinstance(data, dict) and "events" in data:  # Map*.json
        for ev in data["events"]:
            if not ev:
                continue
            for pi, page in enumerate(ev.get("pages", [])):
                process_commands(page.get("list"),
                                   f"{fname}:ev{ev.get('id')}p{pi}", fn)
        if isinstance(data.get("displayName"), str):
            data["displayName"] = fn(data["displayName"],
                                     f"{fname}:displayName") or data["displayName"]
        return data
    if isinstance(data, list):  # database files, CommonEvents, Troops
        for obj in data:
            if not isinstance(obj, dict):
                continue
            if "list" in obj:
                process_commands(obj.get("list"), f"{fname}:{obj.get('id')}", fn)
            if "pages" in obj:
                for page in obj.get("pages", []):
                    process_commands(page.get("list"),
                                     f"{fname}:{obj.get('id')}", fn)
            process_db(obj, fname, fn)
        return data
    if isinstance(data, dict):  # System.json and friends: recurse fully
        def walk_sys(o, path):
            if isinstance(o, str):
                return fn(o, f"{fname}:{path}") or o
            if isinstance(o, list):
                return [walk_sys(x, f"{path}[{i}]") for i, x in enumerate(o)]
            if isinstance(o, dict):
                return {k: walk_sys(x, f"{path}.{k}") for k, x in o.items()}
            return o
        return walk_sys(data, "")
    return data
