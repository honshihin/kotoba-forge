"""One open game project and every operation the UI performs on it.

All checking and writing goes through the core modules. The browser
supplies only the project folder (and optional work/build/font paths);
every file read or written afterwards is derived here, inside the work
and build folders, so the API cannot read or write arbitrary files."""
from __future__ import annotations

import os
import re
import threading

from .. import align, backfill, chunk, extract, flow, font_subset, plugins_js, qa, remap
from ..errors import InputDataError
from ..paths import UnsafeOutputError, guard_not_inputs, guard_outputs, resolve_out_root
from ..walker import DEFAULT_KEEP_KEYS, classify_data_file, leaf_key
from . import messages
from .fsutil import dump_json, version_of, write_atomic

BATCH_SIZE = 250
PAGE_MAX = 200
IMPORT_MAX_FILES = 20
IMPORT_MAX_BYTES = 8 * 1024 * 1024


class UIError(Exception):
    """An error with a code the front end understands."""

    def __init__(self, code, say, status=400, **extra):
        super().__init__(say)
        self.code, self.say, self.status, self.extra = code, say, status, extra

    def payload(self):
        title, nxt = messages.ERROR_TEXT.get(self.code, ("出错了", ""))
        return {"error": dict(code=self.code, title=title, say=self.say,
                              next=nxt, **self.extra)}


def _safe_listdir(p):
    try:
        return os.listdir(p)
    except OSError:
        return []


def _bad(kind, say):
    return {"ok": False, "kind": kind, "say": say}


def _hash(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()[:16]


BATCH_NAME = re.compile(r"^batch-\d{3,6}$")


PACKED_EXT = (".rgss3a", ".rgss2a", ".rgssad", ".dat", ".pak", ".asar", ".enigma")


def find_root(path):
    """Game root for a user-chosen folder (root, data/ or www/ layout),
    or None."""
    p = os.path.realpath(path)
    if os.path.basename(p).lower() == "data" and os.path.isdir(p):
        return os.path.dirname(p)
    if os.path.isdir(os.path.join(p, "data")):
        return p
    if os.path.isdir(os.path.join(p, "www", "data")):
        return os.path.join(p, "www")
    return None


def scan(path):
    """Recognise a game folder. Returns {"ok": True, ...facts} or
    {"ok": False, "kind", "say"} with a plain-language reason."""
    if not isinstance(path, str) or not path.strip():
        return _bad("empty", "请选择或粘贴游戏文件夹的路径。")
    path = path.strip()
    if not os.path.isabs(path):
        return _bad("not_abs", "请填写完整路径（从盘符或 / 开始）。")
    if not os.path.isdir(path):
        return _bad("missing", "这个文件夹不存在，或者没有权限读取。")
    root = find_root(path)
    if root is None:
        names = [n.lower() for n in _safe_listdir(path)]
        if "game.exe" in names or any(n.endswith(PACKED_EXT) for n in names):
            return _bad("packed", "这里找不到 data/ 文件夹，游戏看起来被打包或加密了。"
                        "KOTOBA FORGE 只读取未打包的 RPG Maker MV/MZ 工程，不解包、不解密。")
        return _bad("not_project", "这里没有 data/ 文件夹，不像 RPG Maker MV/MZ 工程。"
                    "请选能看到 data 和 js 的那一层。")
    return _scan_root(root)


def _scan_root(root):
    data = os.path.join(root, "data")
    names = sorted(_safe_listdir(data))
    jsons = [n for n in names if n.lower().endswith(".json")]
    standard = [n for n in jsons if classify_data_file(n)]
    nonstandard = [n for n in jsons if not classify_data_file(n)]
    if not standard:
        return _bad("no_json", "data/ 里没有可读的 RPG Maker JSON 数据（可能被加密或打包）。"
                    "KOTOBA FORGE 不解包、不解密。")
    unreadable = []
    for n in standard:
        try:
            extract.read_json_file(os.path.join(data, n), "data/" + n)
        except InputDataError:
            unreadable.append(n)
    return {"ok": True, "root": root, "name": os.path.basename(root) or root,
            "standard": standard, "nonstandard": nonstandard,
            "unreadable": unreadable, "plugins": _scan_plugins(root)}


def _scan_plugins(root):
    pj = os.path.join(root, "js", "plugins.js")
    if not os.path.isfile(pj):
        return {"present": False, "names": [], "unparsed": []}
    try:
        pf = plugins_js.read(pj)
    except InputDataError:
        return {"present": True, "names": [], "unparsed": ["(整个文件)"]}
    return {"present": True, "names": [e.name for e in pf.valid],
            "unparsed": [e.name for e in pf.errors]}


def list_dir(path):
    """Folder browser: subfolders of ``path`` plus a hint whether each
    looks like a game. File contents are never read here."""
    if not path:
        home = os.path.expanduser("~")
        roots = [home]
        if os.name == "nt":
            roots += [f"{c}:\\" for c in "CDEFGH" if os.path.isdir(f"{c}:\\")]
        return {"path": "", "parent": None,
                "dirs": [{"name": r, "path": r, "game": bool(find_root(r))} for r in roots]}
    p = os.path.realpath(path)
    if not os.path.isdir(p):
        raise UIError("not_found", "这个文件夹不存在。", 404)
    dirs = []
    for n in sorted(_safe_listdir(p), key=str.lower):
        full = os.path.join(p, n)
        if n.startswith(".") or not os.path.isdir(full):
            continue
        dirs.append({"name": n, "path": full, "game": find_root(full) is not None})
        if len(dirs) >= 500:
            break
    parent = os.path.dirname(p)
    return {"path": p, "parent": parent if parent != p else None, "dirs": dirs,
            "game": find_root(p) is not None}


class Project:
    """An opened game. ``work`` holds batches; ``build`` receives output.
    Defaults: <root>/kotoba-work and <root>/kotoba-build (inside the game
    root but outside data/, js/, img/, audio/)."""

    def __init__(self, folder, work=None, build=None):
        info = scan(folder)
        if not info["ok"]:
            raise UIError("not_project", info["say"], 422, kind=info["kind"])
        self.info = info
        self.root = info["root"]
        self.data = os.path.join(self.root, "data")
        self.plugins_js = os.path.join(self.root, "js", "plugins.js")
        self.work = os.path.realpath(work) if work else os.path.join(self.root, "kotoba-work")
        self.batches = os.path.join(self.work, "batches")
        self.set_build(build or os.path.join(self.root, "kotoba-build"))
        guard_outputs(self.data, [("work folder", self.work)])
        self.lock = threading.Lock()

    def set_build(self, path):
        if not path or not os.path.isabs(path):
            raise UIError("bad_request", "输出位置需要完整路径。")
        root, data_dir, js_dir = resolve_out_root(os.path.realpath(path))
        guard_outputs(self.data, [("output data directory", data_dir),
                                  ("output js directory", js_dir)])
        self.build, self.build_data, self.build_js = root, data_dir, js_dir

    def rel(self, p):
        """Show paths relative to the game root when possible."""
        try:
            r = os.path.relpath(p, self.root)
        except ValueError:
            return p
        return p if r.startswith("..") else r.replace(os.sep, "/")

    def summary(self):
        srcs, zhs = align.list_batches(self.batches)
        return {"name": self.info["name"], "root": self.root,
                "standard": self.info["standard"], "nonstandard": self.info["nonstandard"],
                "unreadable": self.info["unreadable"], "plugins": self.info["plugins"],
                "work": self.rel(self.work), "build": self.rel(self.build),
                "work_abs": self.work, "build_abs": self.build,
                "batches": len(srcs), "translations": len(zhs)}

    # ------------------------------------------------------------ extract

    @staticmethod
    def _check_size(size):
        if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 5000:
            raise UIError("bad_request", "每包条数要在 1 到 5000 之间。")

    def extract(self, size=BATCH_SIZE):
        """extract + chunk via the core. If existing batches no longer
        match the game, stop and report; never overwrite them."""
        self._check_size(size)
        report = {}
        pj = self.plugins_js if os.path.exists(self.plugins_js) else None
        entries = extract.extract_dir(self.data, plugins_js=pj, report=report)
        made = chunk.make_batches(entries, size=size)
        existing, _ = align.list_batches(self.batches)
        result = {"entries": len(entries), "batches": len(made),
                  "plugin_entries": sum(1 for b in made for e in b if e["kind"] == "plugin"),
                  "skipped_files": report.get("skipped_data_files", []),
                  "plugins_unparsed": report.get("plugins_js_unparsed", [])}
        if existing:
            old = [align.read_batch(os.path.join(self.batches, n)) for n in existing]
            if not flow.batches_match(existing, old, made):
                old_jp = {e.get("jp") for b in old if isinstance(b, list)
                          for e in b if isinstance(e, dict)}
                new_jp = {e["jp"] for b in made for e in b}
                raise UIError("stale_batches", "现有翻译包和游戏数据对不上：游戏多了 "
                              f"{len(new_jp - old_jp)} 句、少了 {len(old_jp - new_jp)} 句"
                              f"（磁盘上 {len(existing)} 个包，现在应为 {len(made)} 个）。"
                              "什么都没有覆盖。", 409, size=size)
            result["kept_existing"] = True
        for n, batch in enumerate(made, 1):
            path = os.path.join(self.batches, f"batch-{n:03d}.json")
            data = dump_json(batch)
            if version_of(path) != _hash(data):
                write_atomic(path, data)
        return result

    # ------------------------------------------------------------ batches

    def _paths(self, name):
        if not isinstance(name, str) or not BATCH_NAME.match(name):
            raise UIError("bad_request", "翻译包名称不对。")
        src = os.path.join(self.batches, name + ".json")
        if not os.path.isfile(src):
            raise UIError("not_found", f"找不到翻译包 {name}。", 404)
        return src, os.path.join(self.batches, name + "-zh.json")

    def _load(self, name):
        """(source entries, translation entries or None, version)."""
        src_p, zh_p = self._paths(name)
        src = align.read_batch(src_p)
        zh = align.read_batch(zh_p) if os.path.isfile(zh_p) else None
        return src, zh, version_of(zh_p)

    def _findings(self, name, src, zh):
        """QA findings for one batch, from the core qa module only."""
        if zh is None:
            return []
        out = []
        for level, code, where, msg in qa.findings([(name + ".json", src, zh)]):
            parts = where.split(" ", 1)
            out.append({"level": level, "code": code,
                        "id": parts[1] if len(parts) > 1 else None,
                        "batch": name, "message": msg,
                        "title": messages.qa_text(code)[0],
                        "next": messages.qa_text(code)[1]})
        return out

    def batch_list(self):
        srcs, _ = align.list_batches(self.batches)
        out = []
        for s in srcs:
            name = s[:-5]
            src, zh, ver = self._load(name)
            zh_by = {z.get("id"): z for z in (zh or []) if isinstance(z, dict)}
            done = sum(1 for e in src if isinstance(zh_by.get(e["id"], {}).get("zh"), str)
                       and zh_by[e["id"]]["zh"].strip())
            fs = self._findings(name, src, zh)
            out.append({"name": name, "total": len(src), "done": done, "version": ver,
                        "errors": sum(1 for f in fs if f["level"] == "error" and f["code"] != "QA-010"),
                        "warnings": sum(1 for f in fs if f["level"] == "warn"),
                        "plugins": sum(1 for e in src if e.get("kind") == "plugin")})
        return out

    def entries(self, batch="all", filt="all", q="", offset=0, limit=50):
        """One page of entries. Reads batch files on demand, so large
        projects are never sent to the browser in one go."""
        if filt not in ("all", "todo", "issue", "plugin"):
            raise UIError("bad_request", "未知的筛选条件。")
        if not isinstance(q, str) or len(q) > 200:
            raise UIError("bad_request", "搜索词太长。")
        offset, limit = max(0, int(offset)), min(PAGE_MAX, max(1, int(limit)))
        srcs, _ = align.list_batches(self.batches)
        names = [s[:-5] for s in srcs] if batch == "all" else [batch]
        ql = q.strip().lower()
        rows, total, versions = [], 0, {}
        for name in names:
            src, zh, ver = self._load(name)
            versions[name] = ver
            zh_by = {z.get("id"): z for z in (zh or []) if isinstance(z, dict)}
            fby = {}
            for f in self._findings(name, src, zh):
                fby.setdefault(f["id"], []).append(f)
            for e in src:
                z = zh_by.get(e["id"], {})
                t = z.get("zh") if isinstance(z.get("zh"), str) else ""
                fs = fby.get(e["id"], [])
                if filt == "todo" and t.strip():
                    continue
                if filt == "issue" and not any(f["code"] != "QA-010" for f in fs):
                    continue
                if filt == "plugin" and e.get("kind") != "plugin":
                    continue
                if ql and ql not in (e["id"] + "\n" + e["jp"] + "\n" + t + "\n"
                                     + (e.get("first_ref") or "")).lower():
                    continue
                total += 1
                if offset <= total - 1 < offset + limit:
                    ref = e.get("first_ref") or ""
                    key = leaf_key(ref)
                    rows.append({"id": e["id"], "batch": name, "kind": e.get("kind"),
                                 "jp": e["jp"], "zh": t, "note": z.get("note") or "",
                                 "ref": ref, "refs": e.get("refs", 1),
                                 "protected": key if key in DEFAULT_KEEP_KEYS else None,
                                 "codes": [list(s) for s in qa.code_spans(e["jp"])],
                                 "findings": fs})
        return {"total": total, "offset": offset, "limit": limit,
                "rows": rows, "versions": versions}

    # --------------------------------------------------------------- save

    def save(self, name, version, edits):
        """Apply {id: zh} edits to batch ``name`` and replace its -zh file
        atomically. ``version`` must equal the file's current hash, else
        the file changed outside the UI and nothing is written (409)."""
        if not isinstance(edits, dict) or not edits or len(edits) > 5000:
            raise UIError("bad_request", "没有要保存的改动。")
        with self.lock:
            src, zh, ver = self._load(name)
            if version != ver:
                raise UIError("conflict", f"{name}-zh.json 在界面外被改过（或被另一个窗口保存过）。"
                              "这次没有写入。", 409, batch=name)
            src_by = {e["id"]: e for e in src}
            out = [dict(z) for z in (zh or []) if isinstance(z, dict)]
            by = {z.get("id"): z for z in out}
            for i, t in edits.items():
                if i not in src_by:
                    raise UIError("bad_request", f"{i} 不属于 {name}。")
                if not isinstance(t, str) or len(t) > 20000:
                    raise UIError("bad_request", f"{i} 的译文不是文字或太长。")
                if i in by:
                    by[i]["zh"] = t
                    by[i]["jp"] = src_by[i]["jp"]  # saving from the UI re-asserts the source
                else:
                    z = dict(src_by[i], zh=t)
                    out.append(z)
                    by[i] = z
            order = {e["id"]: k for k, e in enumerate(src)}
            out.sort(key=lambda z: order.get(z.get("id"), 10 ** 9))
            _, zh_p = self._paths(name)
            write_atomic(zh_p, dump_json(out))
            return {"version": version_of(zh_p), "saved": len(edits)}

    # ------------------------------------------------------------- import

    def import_files(self, files):
        """Import translated batches. ``files`` is [(filename, bytes)].
        Each file is checked on its own with align (the same rule as QA
        and backfill); only accepted entries are written, a broken file
        writes nothing. Target names come from the filename pattern only."""
        if not isinstance(files, list) or not files:
            raise UIError("bad_request", "没有选择文件。")
        if len(files) > IMPORT_MAX_FILES:
            raise UIError("bad_request", f"一次最多导入 {IMPORT_MAX_FILES} 个文件。")
        reports = []
        for fname, data in files:
            reports.append(self._import_one(fname, data))
        return {"files": reports}

    def _import_one(self, fname, data):
        rep = {"file": os.path.basename(str(fname))[:120], "accepted": 0,
               "rejected": [], "error": None}
        m = re.match(r"^(batch-\d{3,6})-zh\.json$", rep["file"])
        if not m:
            rep["error"] = "文件名要是 batch-NNN-zh.json，才能知道它对应哪个翻译包。"
            return rep
        if len(data) > IMPORT_MAX_BYTES:
            rep["error"] = "文件太大（上限 8 MB）。"
            return rep
        name = m.group(1)
        try:
            src_p, zh_p = self._paths(name)
        except UIError:
            rep["error"] = f"这个工程里没有 {name}。"
            return rep
        import json as _json
        try:
            incoming = _json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as e:
            rep["error"] = f"不是有效的 UTF-8 JSON：{str(e)[:80]}"
            return rep
        if not isinstance(incoming, list):
            rep["error"] = "内容应当是条目列表 [ {id, jp, zh}, … ]。"
            return rep
        with self.lock:
            src = align.read_batch(src_p)
            res = align.align(src, incoming)
            for p in res.problems:
                if p.level == "error" and p.code != "QA-008":
                    rep["rejected"].append({"id": p.id, "code": p.code,
                                            "title": messages.qa_text(p.code)[0]})
            if rep["rejected"]:
                return rep  # a broken file writes nothing at all
            current = align.read_batch(zh_p) if os.path.isfile(zh_p) else []
            by = {z.get("id"): dict(z) for z in current if isinstance(z, dict)}
            for s, z in res.pairs:
                t = z.get("zh")
                if isinstance(t, str) and t.strip():
                    entry = dict(s, zh=t)
                    if isinstance(z.get("note"), str):
                        entry["note"] = z["note"]
                    by[s["id"]] = entry
                    rep["accepted"] += 1
            if rep["accepted"]:
                order = {e["id"]: k for k, e in enumerate(src)}
                out = sorted(by.values(), key=lambda z: order.get(z.get("id"), 10 ** 9))
                write_atomic(zh_p, dump_json(out))
        return rep

    # ------------------------------------------------------------------ qa

    def check(self):
        """Whole-project QA via qa.load_pairs + qa.findings (no UI copy of
        the rules), plus the identifier slots backfill will keep."""
        pairs = qa.load_pairs(self.batches, self.batches)
        out = []
        for level, code, where, msg in qa.findings(pairs):
            parts = where.split(" ", 1)
            out.append({"level": level, "code": code,
                        "batch": parts[0].replace("-zh.json", "").replace(".json", ""),
                        "id": parts[1] if len(parts) > 1 else None, "message": msg,
                        "title": messages.qa_text(code)[0], "next": messages.qa_text(code)[1]})
        protected = []
        for s in align.list_batches(self.batches)[0]:
            for e in align.read_batch(os.path.join(self.batches, s)):
                key = leaf_key(e.get("first_ref") or "")
                if key in DEFAULT_KEEP_KEYS:
                    protected.append({"id": e["id"], "batch": s[:-5], "jp": e["jp"],
                                      "key": key, "ref": e.get("first_ref")})
        errors = [f for f in out if f["level"] == "error"]
        return {"errors": len(errors), "warnings": sum(1 for f in out if f["level"] == "warn"),
                "findings": out, "protected": protected, "batches": len(pairs)}

    # --------------------------------------------------------------- build

    def _backfill(self, dry_run):
        dictionary, align_stats = backfill.load_dictionary(self.batches)
        stats = backfill.backfill_dir(self.data, self.build_data, dictionary,
                                      dry_run=dry_run, js_dir=self.build_js,
                                      dictionary_stats=align_stats)
        return {"dictionary": align_stats, "replaced": stats["replaced"],
                "kept_identifier": stats["kept_redline"],
                "kept_same_text": stats["kept_collision"],
                "plugins_changed": stats["plugins_changes"],
                "plugins_problem": stats["plugins_js_error"],
                "plugins_unparsed": stats["plugins_unparsed"],
                "plugins_rt_fail": stats["plugins_rt_fail"],
                "unknown_copied": stats["unknown_data_files"],
                "problems": backfill.problems(stats, align_stats),
                "build": self.rel(self.build), "build_abs": self.build}

    def preview(self):
        r = self._backfill(dry_run=True)
        r["qa"] = {k: v for k, v in self.check().items() if k in ("errors", "warnings")}
        return r

    def build_now(self):
        """Real backfill. Refused while QA has errors, exactly like
        `kotoba run`. Path guards and staged install are the core's."""
        with self.lock:
            if not align.list_batches(self.batches)[0]:
                raise UIError("no_batches", "还没有翻译包，先抽文字。", 409)
            q = self.check()
            if q["errors"]:
                raise UIError("qa_failed", f"还有 {q['errors']} 个必须修的问题，没有生成。", 409)
            r = self._backfill(dry_run=False)
            r["manifest"] = self.rel(os.path.join(self.build, backfill.MANIFEST_NAME))
            return r

    # ---------------------------------------------------------------- font

    def font(self, font_path, out_dir=None):
        if not font_path or not os.path.isabs(font_path) or not os.path.isfile(font_path):
            raise UIError("bad_request", "请选择一个存在的字体文件（完整路径）。")
        if not font_path.lower().endswith((".ttf", ".otf", ".ttc")):
            raise UIError("bad_request", "只支持 .ttf / .otf / .ttc 字体。")
        out = os.path.realpath(out_dir) if out_dir else os.path.join(self.build, "fonts")
        guard_outputs(self.data, [("font output", out)])
        guard_not_inputs(font_subset.output_paths(out, [font_path]), [font_path])
        if not font_subset.fonttools_available():
            raise UIError("no_fonttools", "这台电脑的 Python 里没有 fontTools，字体裁剪需要它。"
                          "在命令行运行 pip install \"kotoba-forge[fonts]\"，然后重启 kotoba ui。", 409)
        import contextlib
        import io
        import types
        buf_out, buf_err = io.StringIO(), io.StringIO()
        ns = types.SimpleNamespace(batches=self.batches, out_dir=out,
                                   font=[font_path], extra_chars=None)
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            rc = font_subset.run(ns)
        if rc:
            raise UIError("font_failed", "字体裁剪失败：" + (buf_err.getvalue().strip()
                                                     .splitlines() or ["未知原因"])[-1][:200], 422)
        return {"out": self.rel(out), "font": os.path.basename(font_path),
                "log": [l.split(" -> ")[0] if l.startswith("charset") else l
                        for l in buf_out.getvalue().splitlines()
                        if l.startswith(("charset", "subset"))]}

    # --------------------------------------------------------------- remap

    def remap(self, size=BATCH_SIZE):
        """After a game update: re-extract into a new folder, carry old
        translations over by exact source text (core remap), then swap
        folders. The old batches are kept as batches-old-N."""
        self._check_size(size)
        with self.lock:
            base = os.path.join(self.work, "batches-new")
            out = os.path.join(self.work, "batches-remapped")
            for p in (base, out):
                if os.path.exists(p):
                    import shutil
                    shutil.rmtree(p)
            entries = extract.extract_dir(
                self.data, plugins_js=self.plugins_js if os.path.exists(self.plugins_js) else None)
            for n, b in enumerate(chunk.make_batches(entries, size=size), 1):
                write_atomic(os.path.join(base, f"batch-{n:03d}.json"), dump_json(b))
            r = remap.remap_batches(self.batches, base, out)
            if "refused" in r:
                raise UIError("remap_refused", f"{len(r['refused'])} 条旧译文没有 jp 字段，"
                              "无法安全匹配。什么都没改。", 409, problems=r["refused"][:20])
            k = 1
            while os.path.exists(os.path.join(self.work, f"batches-old-{k}")):
                k += 1
            old = os.path.join(self.work, f"batches-old-{k}")
            os.replace(self.batches, old)
            os.replace(out, self.batches)
            import shutil
            shutil.rmtree(base, ignore_errors=True)
            r["old"] = self.rel(old)
            return r
