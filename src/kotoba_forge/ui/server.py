"""`kotoba ui`: standard-library HTTP server bound to 127.0.0.1.

Security: 127.0.0.1 only; random token per start, passed once in the
URL fragment, then sent as X-Kotoba-Token on every API call; Host must
be 127.0.0.1/localhost:<port>; POST only, JSON or octet-stream bodies,
same-origin Origin; strict CSP, nosniff, no-store; size caps; errors
never include tracebacks."""
from __future__ import annotations

import hmac
import json
import os
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlsplit

from ..errors import ConfigError, InputDataError
from ..fsio import InstallError
from ..paths import UnsafeOutputError
from . import model as M
from . import project as P

MAX_JSON = 2 * 1024 * 1024
MAX_UPLOAD = P.IMPORT_MAX_BYTES + 4096
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")


def static_bytes(name):
    return resources.files("kotoba_forge.ui").joinpath("static", name).read_bytes()


class State:
    def __init__(self, token, port):
        self.token, self.port = token, port
        self.project = None
        self.busy = threading.Lock()
        self.last_seen = time.time()
        self.bye_at = 0.0  # desktop shell: pagehide time, 0 while open
        self.job = None


class Handler(BaseHTTPRequestHandler):
    server_version = "kotoba-ui"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    @property
    def st(self):
        return self.server.state

    def log_message(self, fmt, *args):  # no game text or token in logs
        if os.environ.get("KOTOBA_UI_LOG"):
            sys.stderr.write(f"ui: {self.command} {urlsplit(self.path).path}\n")

    def _send(self, status, body, ctype="application/json; charset=utf-8", api=True):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))),
                     ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                     ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                     ("Cross-Origin-Opener-Policy", "same-origin"),
                     ("Cross-Origin-Resource-Policy", "same-origin"),
                     ("Cache-Control", "no-store" if api else "no-cache")):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _err(self, code, say, status):
        self._send(status, P.UIError(code, say, status).payload())

    def _host_ok(self):
        h = (self.headers.get("Host") or "").lower()
        return h in (f"127.0.0.1:{self.st.port}", f"localhost:{self.st.port}")

    def _origin_ok(self):
        o = self.headers.get("Origin")
        return o is None or o in (f"http://127.0.0.1:{self.st.port}",
                                  f"http://localhost:{self.st.port}")

    def _token_ok(self):
        t = self.headers.get("X-Kotoba-Token") or ""
        return hmac.compare_digest(t.encode(), self.st.token.encode())

    def _ctype(self):
        return (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()

    def body(self, limit):
        try:
            n = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            n = -1
        if n < 0 or n > limit:
            self.close_connection = True
            raise P.UIError("too_large", "请求太大。", 413)
        return self.rfile.read(n)

    def json(self):
        if self._ctype() != "application/json":
            raise P.UIError("bad_request", "需要 JSON 请求。", 415)
        try:
            v = json.loads(self.body(MAX_JSON).decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            raise P.UIError("bad_request", "请求不是有效的 JSON。", 400)
        if not isinstance(v, dict):
            raise P.UIError("bad_request", "请求格式不对。", 400)
        return v

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._host_ok():
            return self._err("bad_host", "Host 不对。", 421)
        path = urlsplit(self.path).path
        if path in STATIC:
            name, ctype = STATIC[path]
            return self._send(200, static_bytes(name), ctype, api=False)
        if path.startswith("/api/"):
            return self._api("GET")
        self._err("not_found", "没有这个页面。", 404)

    def do_POST(self):
        if not self._host_ok():
            return self._err("bad_host", "Host 不对。", 421)
        if not self._origin_ok():
            return self._err("bad_origin", "拒绝来自其他网站的请求。", 403)
        self._api("POST")

    def do_PUT(self):
        self._err("bad_request", "不支持这个方法。", 405)

    do_DELETE = do_PATCH = do_OPTIONS = do_PUT

    def _api(self, method):
        if not self._token_ok():
            return self._err("auth", "缺少或错误的访问令牌。请用终端里打印的地址重新打开。", 401)
        self.st.last_seen = time.time()
        u = urlsplit(self.path)
        route = u.path[len("/api/"):]
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        try:
            fn = ROUTES.get((method, route))
            if fn is None:
                raise P.UIError("not_found", "没有这个接口。", 404)
            status, out = fn(self, q)
            self._send(status, out)
        except P.UIError as e:
            self._send(e.status, e.payload())
        except UnsafeOutputError as e:
            say = _clean(str(e).splitlines()[0], self.st) + "。什么都没写。"
            self._send(409, P.UIError("unsafe_output", say, 409, exit_code=4).payload())
        except (InputDataError, ConfigError) as e:
            code = "input_data" if isinstance(e, InputDataError) else "config"
            self._send(422, P.UIError(code, _clean(str(e), self.st), 422).payload())
        except InstallError as e:
            self._send(500, P.UIError("install", _clean(str(e), self.st), 500).payload())
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"ui: unexpected {type(e).__name__} in {route}\n")
            if os.environ.get("KOTOBA_UI_DEBUG"):
                traceback.print_exc()
            self._send(500, P.UIError("internal", f"{type(e).__name__}", 500).payload())


def _clean(text, st):
    """Drop absolute paths from messages: show them relative to the
    project root, and the home folder as ~."""
    p = st.project
    if p is not None:
        text = text.replace(p.root + os.sep, "").replace(p.root, "<游戏>")
    home = os.path.expanduser("~")
    return text.replace(home, "~")


def _proj(h):
    if h.st.project is None:
        raise P.UIError("no_project", "还没有打开游戏。", 409)
    return h.st.project


def _write_task(h, fn):
    """Only one write task at a time (UI-PLAN: one project, one writer)."""
    if not h.st.busy.acquire(blocking=False):
        raise P.UIError("busy", "另一个写操作还在进行。", 409)
    try:
        return fn()
    finally:
        h.st.busy.release()


def r_ping(h, q):
    h.st.bye_at = 0.0
    return 200, {"ok": True}


def r_bye(h, q):
    h.json()
    h.st.bye_at = time.time()
    return 200, {"ok": True}


def r_status(h, q):
    p = h.st.project
    return 200, {"project": p.summary() if p else None,
                 "version": __import__("kotoba_forge").__version__}


def r_dirs(h, q):
    return 200, P.list_dir(h.json().get("path") or "")


def r_scan(h, q):
    return 200, P.scan(h.json().get("path"))


def r_open(h, q):
    b = h.json()
    h.st.project = P.Project(b.get("path"), work=b.get("work") or None,
                             build=b.get("build") or None)
    return 200, {"project": h.st.project.summary()}


def r_set_build(h, q):
    p = _proj(h)
    p.set_build(h.json().get("path"))
    return 200, {"project": p.summary()}


def r_extract(h, q):
    p, size = _proj(h), h.json().get("size", P.BATCH_SIZE)
    return 200, _write_task(h, lambda: p.extract(size))


def r_remap(h, q):
    p, size = _proj(h), h.json().get("size", P.BATCH_SIZE)
    return 200, _write_task(h, lambda: p.remap(size))


def r_batches(h, q):
    return 200, {"batches": _proj(h).batch_list()}


def r_entries(h, q):
    try:
        off, lim = int(q.get("offset", 0)), int(q.get("limit", 50))
    except ValueError:
        raise P.UIError("bad_request", "分页参数不对。")
    return 200, _proj(h).entries(q.get("batch", "all"), q.get("filter", "all"),
                                 q.get("q", ""), off, lim)


def r_save(h, q):
    p, b = _proj(h), h.json()
    return 200, _write_task(h, lambda: p.save(b.get("batch"), b.get("version"), b.get("edits")))


def r_import(h, q):
    """One file per request, raw bytes; the file name travels in a header
    and only selects which batch it targets (never a path)."""
    p = _proj(h)
    if h._ctype() != "application/octet-stream":
        raise P.UIError("bad_request", "导入需要以文件内容上传。", 415)
    from urllib.parse import unquote
    name = unquote(h.headers.get("X-File-Name") or "")
    data = h.body(MAX_UPLOAD)
    return 200, _write_task(h, lambda: p.import_files([(name, data)]))


def r_check(h, q):
    return 200, _proj(h).check()


def r_preview(h, q):
    return 200, _proj(h).preview()


def r_build(h, q):
    p = _proj(h); h.json()
    return 200, _write_task(h, p.build_now)


def r_font(h, q):
    p, b = _proj(h), h.json()
    return 200, _write_task(h, lambda: p.font(b.get("font")))


def r_model_presets(h, q):
    return 200, {"presets": M.PRESETS, "chunk_default": M.CHUNK_DEFAULT,
                 "chunk_min": M.CHUNK_MIN, "chunk_max": M.CHUNK_MAX}


def r_model_test(h, q):
    cfg = M.check_config(h.json())
    try:
        return 200, M.test_connection(cfg)
    except M.ModelError as e:
        raise P.UIError("model", e.say, 422)
    finally:
        cfg["key"] = ""


def r_model_start(h, q):
    p, b = _proj(h), h.json()
    if h.st.job is not None and h.st.job.status()["state"] == "running":
        raise P.UIError("busy", "已经有一个模型翻译任务在跑。", 409)
    h.st.job = M.start_job(p, b)
    return 200, h.st.job.status()


def r_model_job(h, q):
    return 200, {"job": h.st.job.status() if h.st.job else None}


def r_model_cancel(h, q):
    h.json()
    if h.st.job is not None:
        h.st.job.cancel()
    return 200, {"job": h.st.job.status() if h.st.job else None}


ROUTES = {
    ("GET", "ping"): r_ping, ("POST", "bye"): r_bye,
    ("GET", "status"): r_status, ("GET", "batches"): r_batches,
    ("GET", "entries"): r_entries, ("GET", "check"): r_check,
    ("GET", "preview"): r_preview, ("GET", "model-presets"): r_model_presets,
    ("GET", "model-job"): r_model_job,
    ("POST", "dirs"): r_dirs, ("POST", "scan"): r_scan, ("POST", "open"): r_open,
    ("POST", "build-dir"): r_set_build, ("POST", "extract"): r_extract,
    ("POST", "remap"): r_remap, ("POST", "save"): r_save,
    ("POST", "import"): r_import, ("POST", "build"): r_build, ("POST", "font"): r_font,
    ("POST", "model-test"): r_model_test, ("POST", "model-start"): r_model_start,
    ("POST", "model-cancel"): r_model_cancel,
}


def make_server(port=0, project=None, token=None):
    """Create (not start) the server. Binds 127.0.0.1 only."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.state = State(token or secrets.token_urlsafe(32), srv.server_address[1])
    if project:
        srv.state.project = P.Project(project)
    return srv


def url_of(srv):
    return f"http://127.0.0.1:{srv.state.port}/#t={srv.state.token}"


def run(args):
    """`kotoba ui` entry point."""
    try:
        srv = make_server(args.port, args.project)
    except OSError as e:
        print(f"kotoba ui: cannot listen on 127.0.0.1:{args.port}: {e}", file=sys.stderr)
        return 2
    url = url_of(srv)
    print("KOTOBA FORGE UI is running on this computer only (127.0.0.1).")
    print(f"Open: {url}")
    print("Keep this window open. Press Ctrl+C to stop.")
    if not args.no_browser:
        import webbrowser
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - the printed URL is the fallback
            pass
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("stopped")
    finally:
        srv.server_close()
    return 0
