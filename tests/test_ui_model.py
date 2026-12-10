"""Optional model translation, against a local mock OpenAI-compatible
service only. No real provider, key or network is touched."""
import http.client
import json
import os
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(__file__))
from _helpers import TRANS, DemoProject, read_bytes, read_json  # noqa: E402
from kotoba_forge.ui import model as M  # noqa: E402
from kotoba_forge.ui import server  # noqa: E402
from kotoba_forge.ui.project import UIError  # noqa: E402

KEY = "mock-key-do-not-store-12345"


def entries_of(body):
    text = body["messages"][-1]["content"]
    return json.loads(text.split("翻译下面这些条目：\n", 1)[1]) if "条目" in text else []


def good_reply(body):
    rows = [{"id": e["id"], "jp": "模型编的原文", "zh": TRANS[e["jp"]]}
            for e in entries_of(body)]
    return 200, json.dumps({"translations": rows}, ensure_ascii=False)


class Mock:
    """handler(body, n) -> (status, content str) ; records every request."""

    def __init__(self, handler=None):
        self.handler = handler or (lambda b, n: (200, "OK") if not entries_of(b)
                                   else good_reply(b))
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append({"path": self.path, "body": body,
                                       "auth": self.headers.get("Authorization")})
                status, content = outer.handler(body, len(outer.requests))
                if status == 200:
                    data = {"choices": [{"message": {"content": content},
                                         "finish_reason": "stop"}]}
                else:
                    data = {"error": {"message": content}}
                raw = json.dumps(data, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.d = DemoProject()
        self.srv = server.make_server(0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.mock = None

    def tearDown(self):
        if self.mock:
            self.mock.close()
        self.srv.shutdown(); self.srv.server_close(); self.d.cleanup()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.state.port, timeout=15)
        data = json.dumps(body).encode() if body is not None else None
        h = {"X-Kotoba-Token": self.srv.state.token}
        if data:
            h["Content-Type"] = "application/json"
        c.request(method, path, data, h)
        r = c.getresponse(); out = json.loads(r.read() or b"{}"); c.close()
        return r.status, out

    def setup_game(self, handler=None):
        self.mock = Mock(handler)
        self.assertEqual(self.req("POST", "/api/open", {"path": self.d.game})[0], 200)
        self.assertEqual(self.req("POST", "/api/extract", {"size": 250})[0], 200)

    def cfg(self, **kw):
        return {"url": self.mock.url, "model": "mock-1", "key": KEY,
                "scope": "all", "size": 25, **kw}

    def wait_job(self, timeout=30):
        end = time.time() + timeout
        while time.time() < end:
            job = self.req("GET", "/api/model-job")[1]["job"]
            if job and job["state"] != "running":
                return job
            time.sleep(0.05)
        self.fail("job did not finish")

    def zh(self):
        p = os.path.join(self.d.game, "kotoba-work", "batches", "batch-001-zh.json")
        return {e["id"]: e for e in read_json(p)} if os.path.exists(p) else {}

    def test_presets_and_url_rules(self):
        s, r = self.req("GET", "/api/model-presets")
        self.assertEqual(s, 200)
        ids = [p["id"] for p in r["presets"]]
        self.assertEqual(ids, ["deepseek", "qwen", "kimi", "glm", "doubao", "minimax",
                               "ollama", "lmstudio", "llamacpp", "custom"])
        self.assertIn("ep-", [p for p in r["presets"] if p["id"] == "doubao"][0]["note"])
        self.assertEqual(M.check_url("https://api.deepseek.com"),
                         ("https://api.deepseek.com/chat/completions", "public"))
        self.assertEqual(M.check_url("http://127.0.0.1:11434/v1/")[1], "loopback")
        self.assertEqual(M.check_url("http://192.168.1.20:8080/v1")[1], "private")
        self.assertTrue(M.check_url("https://x.example/v1/chat/completions")[0]
                        .endswith("/v1/chat/completions"))
        for bad in ("http://api.example.com/v1", "https://user:pw@api.example.com/v1",
                    "ftp://x", "api.example.com", "https://x.example/v1?key=1", ""):
            with self.assertRaises(UIError, msg=bad):
                M.check_url(bad)

    def test_parse_reply(self):
        entries = [{"id": f"T{i:05d}", "jp": "x"} for i in range(1, 6)]
        text = "```json\n" + json.dumps({"translations": [
            {"id": "T00001", "zh": "一"}, {"id": "T00002", "zh": "二"},
            {"id": "T00002", "zh": "又一个二"},          # duplicate: dropped
            {"id": "T99999", "zh": "不认识"},            # unknown
            {"id": "T00003", "zh": 3},                   # non-string
            {"id": "T00004", "zh": "  "}]}, ensure_ascii=False) + "\n```"
        self.assertEqual(M.parse_reply(text, entries), {"T00001": "一"})
        with self.assertRaises(M.ModelError):
            M.parse_reply("我翻好了！", entries)

    def test_connection_success_and_key_never_stored(self):
        self.setup_game()
        s, r = self.req("POST", "/api/model-test", self.cfg())
        self.assertEqual(s, 200); self.assertEqual(r["kind"], "loopback")
        self.assertNotIn(KEY, json.dumps(r))
        s, _ = self.req("POST", "/api/model-start", self.cfg(size=10, notes="ゆうしゃ＝勇者"))
        self.assertEqual(s, 200)
        job = self.wait_job()
        self.assertEqual((job["state"], job["done"], job["failed"], job["total"]),
                         ("done", 36, 0, 36))
        self.assertNotIn(KEY, json.dumps(job))
        # only universal fields, auth header sent, no absolute paths in prompt
        sent = [q for q in self.mock.requests if entries_of(q["body"])]
        self.assertTrue(sent)
        for q in sent:
            self.assertEqual(set(q["body"]), {"model", "messages", "temperature"})
            self.assertEqual(q["auth"], "Bearer " + KEY)
            self.assertEqual(q["path"], "/v1/chat/completions")
            self.assertNotIn(self.d.game, json.dumps(q["body"], ensure_ascii=False))
        self.assertIn("ゆうしゃ＝勇者", sent[0]["body"]["messages"][-1]["content"])
        # model's invented jp ignored; control codes saved verbatim; QA clean
        src = read_json(os.path.join(self.d.game, "kotoba-work", "batches", "batch-001.json"))
        coded = [e for e in src if "\\V[" in e["jp"]][0]
        self.assertEqual(self.zh()[coded["id"]]["jp"], coded["jp"])
        self.assertIn("\\V[", self.zh()[coded["id"]]["zh"])
        self.assertEqual(self.req("GET", "/api/check")[1]["errors"], 0)
        for root, _, files in os.walk(self.d.game):
            for f in files:
                self.assertNotIn(KEY.encode(), read_bytes(os.path.join(root, f)))

    def test_auth_and_rate_limit_stop(self):
        for status, word in ((401, "Key"), (429, "限流")):
            with self.subTest(status=status):
                self.setup_game(lambda b, n, s=status: (s, "nope " + KEY))
                self.req("POST", "/api/model-start", self.cfg())
                job = self.wait_job()
                self.assertEqual(job["state"], "error")
                self.assertIn(word, job["message"])
                self.assertNotIn(KEY, job["message"])   # server text is scrubbed
                self.assertEqual(len(self.mock.requests), 1)   # no retry storm
                self.mock.close(); self.mock = None
                self.srv.state.project = None; self.srv.state.job = None

    def test_transient_retried_once(self):
        def handler(body, n):
            return (500, "boom") if n == 1 else good_reply(body)
        self.setup_game(handler)
        self.req("POST", "/api/model-start", self.cfg(size=100))
        job = self.wait_job()
        self.assertEqual((job["state"], job["done"]), ("done", 36))

    def test_refused_line_is_split_out_not_fatal(self):
        def handler(body, n):
            if any(e["id"] == "T00002" for e in entries_of(body)):
                return 400, "content review"
            return good_reply(body)
        self.setup_game(handler)
        self.req("POST", "/api/model-start", self.cfg(size=25))
        job = self.wait_job()
        self.assertEqual((job["state"], job["done"], job["failed"]), ("done", 35, 1))
        self.assertNotIn("T00002", self.zh())

    def test_bad_json_chunk_left_untranslated(self):
        first = {"T00001", "T00002", "T00003", "T00004"}

        def handler(body, n):
            if {e["id"] for e in entries_of(body)} <= first:
                return 200, "翻好了，但是忘了 JSON"
            return good_reply(body)
        self.setup_game(handler)
        self.req("POST", "/api/model-start", self.cfg(size=4))
        job = self.wait_job()
        self.assertEqual((job["state"], job["done"], job["failed"]), ("done", 32, 4))

    def test_missing_entries_and_resume_skips_done(self):
        def partial(body, n):
            rows = [{"id": e["id"], "zh": TRANS[e["jp"]]}
                    for e in entries_of(body) if e["id"] != "T00003"]
            return 200, json.dumps({"translations": rows}, ensure_ascii=False)
        self.setup_game(partial)
        self.req("POST", "/api/model-start", self.cfg(size=100))
        job = self.wait_job()
        self.assertEqual((job["done"], job["failed"]), (35, 1))
        # resume: only the missing line is sent again
        self.mock.handler = lambda b, n: good_reply(b)
        self.mock.requests.clear()
        self.req("POST", "/api/model-start", self.cfg(size=100))
        job = self.wait_job()
        self.assertEqual((job["total"], job["done"]), (1, 1))
        self.assertEqual([e["id"] for q in self.mock.requests for e in entries_of(q["body"])],
                         ["T00003"])
        # explicit retranslate of the current batch sends everything again
        self.mock.requests.clear()
        self.req("POST", "/api/model-start",
                 self.cfg(size=100, scope="batch-001", retranslate=True))
        self.assertEqual(self.wait_job()["done"], 36)

    def test_cancel_between_requests(self):
        def slow(body, n):
            time.sleep(0.25)
            return good_reply(body)
        self.setup_game(slow)
        self.req("POST", "/api/model-start", self.cfg(size=1))
        time.sleep(0.1)
        self.req("POST", "/api/model-cancel", {})
        job = self.wait_job()
        self.assertEqual(job["state"], "cancelled")
        self.assertLess(job["done"], 36)

    def test_external_edit_conflict_stops_job(self):
        zh_p = os.path.join(self.d.game, "kotoba-work", "batches", "batch-001-zh.json")

        def meddle(body, n):
            with open(zh_p, "w", encoding="utf-8") as f:
                json.dump([], f)
            return good_reply(body)
        self.setup_game(meddle)
        self.req("POST", "/api/model-start", self.cfg(size=10))
        job = self.wait_job()
        self.assertEqual(job["state"], "error")
        self.assertIn("界面外被改过", job["message"])
        self.assertEqual(read_json(zh_p), [])   # external file not overwritten

    def test_one_job_at_a_time_and_validation(self):
        def slow(body, n):
            time.sleep(0.4)
            return good_reply(body)
        self.setup_game(slow)
        self.assertEqual(self.req("POST", "/api/model-start", self.cfg(size=1))[0], 200)
        self.assertEqual(self.req("POST", "/api/model-start", self.cfg())[0], 409)
        self.req("POST", "/api/model-cancel", {})
        self.wait_job()
        self.assertEqual(self.req("POST", "/api/model-start", self.cfg(size=0))[0], 400)
        self.assertEqual(self.req("POST", "/api/model-start", self.cfg(model=""))[0], 400)
        self.assertEqual(self.req("POST", "/api/model-start",
                                  self.cfg(scope="batch-999"))[0], 404)


if __name__ == "__main__":
    unittest.main()
