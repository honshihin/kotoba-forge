"""Optional translation through the user's own model.

One OpenAI Chat Completions compatible client, standard library only.
KOTOBA FORGE ships no model and no key: the user points this at a local
server (Ollama, LM Studio, llama.cpp) or at an API they pay for. The key
lives only in the page memory and in the job object for one run; it is
never written to disk, logs or error messages.

Safety of results does not depend on the model behaving: replies are
matched back by id against the source batch (the model's idea of the
source text is never trusted), unknown/duplicate/non-string entries are
dropped, every small chunk is saved atomically with the same hash
conflict check as manual edits, and QA still gates the build.
"""
from __future__ import annotations

import ipaddress
import json
import re
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .. import align
from .project import UIError

# Addresses are starting points the user can edit; model names are hints
# only, because they go stale faster than this file.
PRESETS = [
    {"id": "deepseek", "label": "DeepSeek", "url": "https://api.deepseek.com",
     "hint": "例如 deepseek-flash", "note": ""},
    {"id": "qwen", "label": "通义千问（阿里云百炼）",
     "url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
     "hint": "例如 qwen3.7-plus",
     "note": "地域或业务空间专属域名可能不同，按控制台给的地址改。"},
    {"id": "kimi", "label": "Kimi（Moonshot）", "url": "https://api.moonshot.cn/v1",
     "hint": "例如 kimi-k3", "note": ""},
    {"id": "glm", "label": "智谱 GLM", "url": "https://open.bigmodel.cn/api/paas/v4",
     "hint": "例如 glm-5.3-flash", "note": ""},
    {"id": "doubao", "label": "豆包（火山方舟）",
     "url": "https://ark.cn-beijing.volces.com/api/v3",
     "hint": "常填 ep- 开头的接入点 ID",
     "note": "模型名一栏常填 ep- 开头的接入点 ID，不是模型名字。"},
    {"id": "minimax", "label": "MiniMax", "url": "https://api.minimax.cn/v1",
     "hint": "例如 MiniMax-M3", "note": ""},
    {"id": "ollama", "label": "Ollama（本地）", "url": "http://127.0.0.1:11434/v1",
     "hint": "本地已拉取的模型名", "note": "本地服务通常不用 API Key。"},
    {"id": "lmstudio", "label": "LM Studio（本地）", "url": "http://127.0.0.1:1234/v1",
     "hint": "LM Studio 里已加载的模型名", "note": "本地服务通常不用 API Key。"},
    {"id": "llamacpp", "label": "llama.cpp（本地）", "url": "http://127.0.0.1:8080/v1",
     "hint": "llama-server 加载的模型名", "note": "本地服务通常不用 API Key。"},
    {"id": "custom", "label": "自定义 OpenAI 兼容接口", "url": "",
     "hint": "服务商给的模型名",
     "note": "填服务商的 OpenAI 兼容地址（通常以 /v1 结尾）。"},
]

TIMEOUT = 180          # one request; local models can be slow
MAX_RESPONSE = 2 * 1024 * 1024
CHUNK_DEFAULT = 25
CHUNK_MIN, CHUNK_MAX = 1, 100


class ModelError(Exception):
    """kind: auth | rate | fatal | transient | chunk (skip this chunk)."""

    def __init__(self, kind, say):
        super().__init__(say)
        self.kind, self.say = kind, say


def _host_kind(host):
    """'loopback' | 'private' | 'public' for a hostname."""
    h = (host or "").lower().strip("[]")
    if h == "localhost" or h.endswith(".localhost"):
        return "loopback"
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return "private" if h.endswith(".local") else "public"
    if ip.is_loopback:
        return "loopback"
    if ip.is_private or ip.is_link_local:
        return "private"
    return "public"


def check_url(url):
    """Validate a user-typed endpoint. Returns (chat_url, host_kind).

    http is allowed only to this computer or a private network (a model
    on the LAN is a real setup); a public http address would send the
    key and the game text in clear, so it is refused."""
    if not isinstance(url, str) or not url.strip() or len(url) > 500:
        raise UIError("bad_request", "请填写模型接口地址。")
    u = urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise UIError("bad_request", "接口地址要以 http:// 或 https:// 开头。")
    if u.username or u.password:
        raise UIError("bad_request", "接口地址里不要带用户名和密码，Key 填在下面的输入框。")
    if u.query or u.fragment:
        raise UIError("bad_request", "接口地址里不要带 ? 或 # 后面的部分。")
    kind = _host_kind(u.hostname)
    if u.scheme == "http" and kind == "public":
        raise UIError("bad_request", "公网接口要用 https://，不然 Key 和游戏文本是明文发送的。"
                      "http:// 只用于本机或局域网模型。")
    base = url.strip().rstrip("/")
    if not base.endswith("/chat/completions"):
        base += "/chat/completions"
    return base, kind


def check_config(body):
    """{url, model, key} from the page, validated. The key stays in
    memory only and is never echoed back."""
    if not isinstance(body, dict):
        raise UIError("bad_request", "模型设置格式不对。")
    chat_url, kind = check_url(body.get("url"))
    model = body.get("model")
    if not isinstance(model, str) or not model.strip() or len(model) > 200:
        raise UIError("bad_request", "请填写模型名（豆包常填 ep- 开头的接入点 ID）。")
    key = body.get("key") or ""
    if not isinstance(key, str) or len(key) > 500:
        raise UIError("bad_request", "API Key 格式不对。")
    return {"url": chat_url, "kind": kind, "model": model.strip(), "key": key.strip()}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # never forward the Authorization header elsewhere


def _opener(kind):
    # Environment proxies may be needed for cloud APIs, but a model on
    # this computer or the LAN must be reached directly.
    proxy = urllib.request.ProxyHandler({} if kind != "public" else None)
    return urllib.request.build_opener(proxy, _NoRedirect())


def _short(text, key=""):
    text = " ".join(str(text).split())
    if key:
        text = text.replace(key, "…")
    return text[:200]


def chat(cfg, messages, timeout=TIMEOUT):
    """One Chat Completions call. Only fields every compatible service
    understands: model, messages, temperature. Returns the reply text."""
    data = json.dumps({"model": cfg["model"], "messages": messages,
                       "temperature": 0.2}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(cfg["url"], data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if cfg["key"]:
        req.add_header("Authorization", "Bearer " + cfg["key"])
    try:
        with _opener(cfg["kind"]).open(req, timeout=timeout) as r:
            raw = r.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as e:
        try:
            detail = _short(e.read(2000).decode("utf-8", "replace"), cfg["key"])
        except Exception:  # noqa: BLE001
            detail = ""
        say = f"模型服务回了 HTTP {e.code}" + (f"：{detail}" if detail else "。")
        if e.code in (401, 403):
            raise ModelError("auth", say + "检查 API Key 和模型权限。")
        if e.code == 429:
            raise ModelError("rate", say + "被限流了，已经翻好的都保存了，稍后再继续。")
        if e.code == 404:
            raise ModelError("fatal", say + "多半是接口地址或模型名不对。")
        if e.code >= 500:
            raise ModelError("transient", say)
        raise ModelError("chunk", say)  # 400 etc: often content review
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ModelError("transient", "连不上模型服务，或者等太久了："
                         + _short(getattr(e, "reason", e), cfg["key"]))
    if len(raw) > MAX_RESPONSE:
        raise ModelError("chunk", "模型回的内容太大，这一批没有使用。")
    try:
        out = json.loads(raw.decode("utf-8"))
        choice = out["choices"][0]
        content = choice["message"]["content"]
    except (ValueError, UnicodeDecodeError, KeyError, IndexError, TypeError):
        raise ModelError("chunk", "模型服务的回复不是 OpenAI 兼容的 Chat Completions 格式。")
    if not isinstance(content, str):
        raise ModelError("chunk", "模型回复的正文不是文字。")
    if choice.get("finish_reason") == "content_filter" or not content.strip():
        raise ModelError("chunk", "模型没有给出译文（可能是内容审核拦截）。")
    return content


def chat_retry(cfg, messages, timeout=TIMEOUT):
    """Transient failures (timeout, 5xx, network) get exactly one retry,
    then the job stops with everything finished so far kept."""
    try:
        return chat(cfg, messages, timeout)
    except ModelError as e:
        if e.kind != "transient":
            raise
        try:
            return chat(cfg, messages, timeout)
        except ModelError as e2:
            if e2.kind == "transient":
                raise ModelError("fatal", e2.say + "重试一次还是不行，已经翻好的都保存了。")
            raise


def test_connection(cfg):
    reply = chat(cfg, [{"role": "user", "content": "只回复：OK"}], timeout=60)
    return {"ok": True, "kind": cfg["kind"], "reply": _short(reply, cfg["key"])[:60]}


SYSTEM = (
    "你是 RPG Maker 游戏的日译中译者。只输出一个 JSON 对象，不要解释，不要 markdown。\n"
    '格式：{"translations":[{"id":"T00001","zh":"译文"}]}\n'
    "规则：\n"
    "1. 输入的每一条都要回一条，id 原样照抄，不要增加、合并或改编号。\n"
    "2. 控制符（如 \\V[1]、\\C[2]、\\I[10]、\\N[1]、\\G、\\!、\\.、\\|、\\^、\\$、\\{、\\}、\\\\）"
    "和占位符（如 %1、{0}）必须原样保留，个数和参数不变，位置跟着语义走。\n"
    "3. 换行保留；原文是 JSON 或插件参数结构时，只翻引号里的日文，括号、引号、逗号、键名原样保留。\n"
    "4. 译文里不要残留日文假名；人名、地名按术语说明，没有说明就全程用同一种译法。\n"
    "5. 台词要像游戏台词，不要加原文没有的说明、括号注释或引号。")


def _messages(entries, notes):
    user = ""
    if notes.strip():
        user += "术语和风格说明（必须遵守）：\n" + notes.strip() + "\n\n"
    user += "翻译下面这些条目：\n" + json.dumps(
        [{"id": e["id"], "kind": e.get("kind") or "text", "jp": e["jp"]}
         for e in entries], ensure_ascii=False)
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": user}]


def parse_reply(text, entries):
    """{id: zh} for the entries the model answered properly. Accepts a
    bare JSON object or one inside a markdown fence; unknown ids,
    duplicates and non-strings are dropped, missing ids stay untranslated."""
    body = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)\s*```", body, re.S)
    if m:
        body = m.group(1)
    else:
        a, b = body.find("{"), body.rfind("}")
        if a >= 0 and b > a:
            body = body[a:b + 1]
    try:
        data = json.loads(body)
    except ValueError:
        raise ModelError("chunk", "模型回的不是 JSON，这一批没有使用。")
    rows = data.get("translations") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ModelError("chunk", "模型回的 JSON 里没有 translations 列表。")
    want = {e["id"] for e in entries}
    out, dup = {}, set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        i, zh = r.get("id"), r.get("zh")
        if i not in want or not isinstance(zh, str) or not zh.strip() or len(zh) > 20000:
            continue
        if i in out:
            dup.add(i)
            continue
        out[i] = zh
    for i in dup:      # two answers for one id: trust neither
        out.pop(i, None)
    return out


class Job:
    """One background translation run. Progress is polled; cancelling
    takes effect between requests."""

    def __init__(self, project, cfg, scope, size, retranslate, notes):
        self.p, self.cfg = project, cfg
        self.size, self.retranslate, self.notes = size, retranslate, notes
        srcs, _ = align.list_batches(project.batches)
        names = [s[:-5] for s in srcs]
        if scope != "all":
            if scope not in names:
                raise UIError("not_found", f"找不到翻译包 {scope}。", 404)
            names = [scope]
        self.plan = []          # [(batch, [ids])]
        for name in names:
            ids = [e["id"] for e in self._targets(name)]
            if ids:
                self.plan.append((name, ids))
        self.total = sum(len(ids) for _, ids in self.plan)
        self.done = self.failed = 0
        self.state = "running"  # running | done | cancelled | error
        self.current = None
        self.message = ""
        self.failures = []
        self.cancel_event = threading.Event()
        self.lock = threading.Lock()

    def _targets(self, name):
        src, zh, _ = self.p._load(name)
        zh_by = {z.get("id"): z for z in (zh or []) if isinstance(z, dict)}
        if self.retranslate:
            return list(src)
        return [e for e in src
                if not (isinstance(zh_by.get(e["id"], {}).get("zh"), str)
                        and zh_by[e["id"]]["zh"].strip())]

    def status(self):
        with self.lock:
            return {"state": self.state, "total": self.total, "done": self.done,
                    "failed": self.failed, "current": self.current,
                    "message": self.message, "failures": list(self.failures[-10:]),
                    "kind": self.cfg["kind"], "model": self.cfg["model"]}

    def cancel(self):
        self.cancel_event.set()

    def _fail(self, name, entries, say):
        with self.lock:
            self.failed += len(entries)
            self.failures.append({"batch": name,
                                  "ids": [e["id"] for e in entries][:5],
                                  "count": len(entries), "say": say})

    def run(self):
        try:
            for name, ids in self.plan:
                with self.lock:
                    self.current = name
                for i in range(0, len(ids), self.size):
                    if self.cancel_event.is_set():
                        return self._finish("cancelled", "已取消。已经翻好的都保存了，"
                                            "下次开始会跳过它们。")
                    self._chunk(name, ids[i:i + self.size])
            self._finish("done", "")
        except ModelError as e:
            self._finish("error", e.say)
        except UIError as e:      # hash conflict etc: stop, never overwrite
            self._finish("error", e.say)
        except Exception as e:  # noqa: BLE001
            self._finish("error", f"出了意外错误（{type(e).__name__}），已经翻好的都保存了。")
        finally:
            self.cfg["key"] = ""  # the key does not outlive the run

    def _finish(self, state, message):
        with self.lock:
            self.state, self.message, self.current = state, message, None

    def _chunk(self, name, ids):
        """Translate one small chunk. A chunk the service refuses (400,
        content review) is split in half so one flagged line does not
        take its neighbours down; a single refused line stays untranslated."""
        if self.cancel_event.is_set():
            return
        src, zh, version = self.p._load(name)
        src_by = {e["id"]: e for e in src}
        zh_by = {z.get("id"): z for z in (zh or []) if isinstance(z, dict)}
        entries = []
        for i in ids:
            if i not in src_by:
                continue
            t = zh_by.get(i, {}).get("zh")
            if not self.retranslate and isinstance(t, str) and t.strip():
                with self.lock:
                    self.done += 1     # translated since planning: skip
                continue
            entries.append(src_by[i])
        if not entries:
            return
        try:
            reply = chat_retry(self.cfg, _messages(entries, self.notes))
            got = parse_reply(reply, entries)
        except ModelError as e:
            if e.kind != "chunk":
                raise
            if len(entries) > 1 and not self.cancel_event.is_set():
                half = len(entries) // 2
                self._chunk(name, [e["id"] for e in entries[:half]])
                self._chunk(name, [e["id"] for e in entries[half:]])
                return
            return self._fail(name, entries, e.say)
        if got:
            self.p.save(name, version, got)   # atomic; conflict raises UIError
        missed = [e for e in entries if e["id"] not in got]
        with self.lock:
            self.done += len(got)
        if missed:
            self._fail(name, missed, "模型漏了这些条目（或回了重复/不合格式的答案），保持未翻。")


def start_job(project, body):
    cfg = check_config(body)
    size = body.get("size", CHUNK_DEFAULT)
    if isinstance(size, bool) or not isinstance(size, int) or not CHUNK_MIN <= size <= CHUNK_MAX:
        raise UIError("bad_request", f"每请求条数要在 {CHUNK_MIN} 到 {CHUNK_MAX} 之间。")
    notes = body.get("notes") or ""
    if not isinstance(notes, str) or len(notes) > 8000:
        raise UIError("bad_request", "术语和风格说明太长。")
    job = Job(project, cfg, body.get("scope") or "all", size,
              bool(body.get("retranslate")), notes)
    if not job.total:
        job._finish("done", "没有要翻的条目。")
        return job
    threading.Thread(target=job.run, daemon=True, name="kotoba-model").start()
    return job
