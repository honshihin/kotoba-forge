"""Local UI: security boundaries and the real Demo flow over HTTP."""
import http.client
import json
import os
import shutil
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from _helpers import ROOT, TRANS, DemoProject, read_json, snapshot, write_json  # noqa: E402
from kotoba_forge.ui import project as P  # noqa: E402
from kotoba_forge.ui import server  # noqa: E402


class UITest(unittest.TestCase):
    def setUp(self):
        self.d = DemoProject()
        self.srv = server.make_server(0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.state.port
        self.tok = self.srv.state.token

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close(); self.d.cleanup()

    def req(self, method, path, body=None, headers=None, token=True, host=None):
        h = {}
        if token:
            h["X-Kotoba-Token"] = self.tok
        data = None
        if isinstance(body, dict):
            data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        elif body is not None:
            data = body; h["Content-Type"] = "application/octet-stream"
        h.update(headers or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.putrequest(method, path, skip_host=True)
        c.putheader("Host", host or f"127.0.0.1:{self.port}")
        for k, v in h.items():
            c.putheader(k, v)
        if data is not None:
            c.putheader("Content-Length", str(len(data)))
        c.endheaders(data)
        r = c.getresponse(); raw = r.read(); heads = dict(r.getheaders()); c.close()
        try:
            out = json.loads(raw)
        except ValueError:
            out = raw
        return r.status, heads, out

    def open_extract(self):
        s, _, _ = self.req("POST", "/api/open", {"path": self.d.game})
        self.assertEqual(s, 200)
        s, _, r = self.req("POST", "/api/extract", {"size": 250})
        self.assertEqual(s, 200); return r

    def batches_dir(self):
        return os.path.join(self.d.game, "kotoba-work", "batches")

    def test_security_boundaries(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        s, h, _ = self.req("GET", "/")
        self.assertEqual(s, 200)
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.req("GET", "/api/status", token=False)[0], 401)
        self.assertEqual(self.req("GET", "/api/status",
                                  headers={"X-Kotoba-Token": "wrong"})[0], 401)
        self.assertEqual(self.req("GET", "/api/status", host="evil.example")[0], 421)
        self.assertEqual(self.req("POST", "/api/open", {"path": self.d.game},
                                  headers={"Origin": "http://evil.example"})[0], 403)
        # CSRF shape: no token header, form-ish content type
        self.assertEqual(self.req("POST", "/api/open", b"path=x", token=False,
                                  headers={"Content-Type": "text/plain"})[0], 401)
        self.assertEqual(self.req("POST", "/api/open", b"{}",
                                  headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.req("GET", "/api/status")[1]["Cache-Control"], "no-store")
        self.assertEqual(self.req("GET", "/../pyproject.toml")[0], 404)
        self.assertEqual(self.req("PUT", "/api/status")[0], 405)

    def test_static_and_package_data(self):
        for path in ("/", "/app.js", "/app.css"):
            s, _, body = self.req("GET", path)
            self.assertEqual(s, 200); self.assertTrue(body)
            text = body.decode() if isinstance(body, bytes) else str(body)
            self.assertNotIn("https://", text.replace("http://www.w3.org/2000/svg", ""))
        toml = open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8").read()
        self.assertIn('"kotoba_forge.ui"', toml)
        self.assertIn("static/*.js", toml)

    def test_project_recognition(self):
        self.assertTrue(P.scan(self.d.game)["ok"])
        self.assertTrue(P.scan(self.d.data)["ok"])  # data/ accepted
        packed = os.path.join(self.d.tmp, "packed"); os.makedirs(packed)
        open(os.path.join(packed, "Game.exe"), "w").close()
        r = P.scan(packed)
        self.assertFalse(r["ok"]); self.assertIn("不解包", r["say"])
        self.assertFalse(P.scan("relative/path")["ok"])

    def test_demo_flow_and_source_untouched(self):
        before = snapshot(os.path.join(self.d.game, "data")), snapshot(os.path.join(self.d.game, "js"))
        r = self.open_extract()
        self.assertEqual((r["entries"], r["batches"]), (36, 1))
        # pagination
        s, _, page = self.req("GET", "/api/entries?offset=0&limit=5")
        self.assertEqual((page["total"], len(page["rows"])), (36, 5))
        s, _, page2 = self.req("GET", "/api/entries?offset=35&limit=5")
        self.assertEqual(len(page2["rows"]), 1)
        # bad import writes nothing
        bad = json.dumps([{"id": "T00001", "zh": "勇者"}]).encode()  # no jp
        s, _, rep = self.req("POST", "/api/import", bad,
                             headers={"X-File-Name": "batch-001-zh.json"})
        self.assertEqual(rep["files"][0]["accepted"], 0)
        self.assertFalse(os.path.exists(os.path.join(self.batches_dir(), "batch-001-zh.json")))
        # traversal in file name cannot choose a path
        s, _, rep = self.req("POST", "/api/import", bad,
                             headers={"X-File-Name": "..%2F..%2Fevil.json"})
        self.assertTrue(rep["files"][0]["error"])
        # good import, QA, preview, build
        src = read_json(os.path.join(self.batches_dir(), "batch-001.json"))
        zh = [{**e, "zh": TRANS[e["jp"]]} for e in src]
        s, _, rep = self.req("POST", "/api/import",
                             json.dumps(zh, ensure_ascii=False).encode(),
                             headers={"X-File-Name": "batch-001-zh.json"})
        self.assertEqual(rep["files"][0]["accepted"], 36)
        s, _, chk = self.req("GET", "/api/check")
        self.assertEqual(chk["errors"], 0)
        s, _, prev = self.req("GET", "/api/preview")
        self.assertEqual(prev["replaced"], 35)
        self.assertFalse(os.path.exists(os.path.join(self.d.game, "kotoba-build", "data")))
        s, _, built = self.req("POST", "/api/build", {})
        self.assertEqual(s, 200); self.assertEqual(built["replaced"], 35)
        self.assertTrue(os.path.isfile(os.path.join(
            self.d.game, "kotoba-build", "build-manifest.json")))
        after = snapshot(os.path.join(self.d.game, "data")), snapshot(os.path.join(self.d.game, "js"))
        self.assertEqual(before, after)

    def test_save_conflict_and_qa_gate(self):
        self.open_extract()
        s, _, page = self.req("GET", "/api/entries?limit=1")
        ver = page["versions"]["batch-001"]
        s, _, _ = self.req("POST", "/api/save", {"batch": "batch-001", "version": ver,
                                                 "edits": {"T00001": "勇者"}})
        self.assertEqual(s, 200)
        s, _, err = self.req("POST", "/api/save", {"batch": "batch-001", "version": ver,
                                                   "edits": {"T00001": "别人"}})
        self.assertEqual(s, 409); self.assertEqual(err["error"]["code"], "conflict")
        # QA errors remain (missing entries): build refused
        self.assertGreater(self.req("GET", "/api/check")[2]["errors"], 0)
        self.assertEqual(self.req("POST", "/api/build", {})[0], 409)
        # traversal batch names rejected
        self.assertEqual(self.req("GET", "/api/entries?batch=..%2F..%2Fetc")[0], 400)

    def test_dangerous_output_and_symlink(self):
        self.open_extract()
        s, _, err = self.req("POST", "/api/build-dir", {"path": self.d.data})
        self.assertIn(s, (409, 422))
        link = os.path.join(self.d.tmp, "link-to-data")
        try:
            os.symlink(self.d.data, link)
        except (OSError, NotImplementedError):
            self.skipTest("no symlinks here")
        s, _, _ = self.req("POST", "/api/build-dir", {"path": link})
        self.assertIn(s, (409, 422))

    def test_stale_batches_and_remap(self):
        self.open_extract()
        src = read_json(os.path.join(self.batches_dir(), "batch-001.json"))
        write_json([{**e, "zh": TRANS[e["jp"]]} for e in src],
                   os.path.join(self.batches_dir(), "batch-001-zh.json"))
        actors = read_json(os.path.join(self.d.data, "Actors.json"))
        actors[1]["name"] = "あたらしい名前"
        write_json(actors, os.path.join(self.d.data, "Actors.json"))
        s, _, err = self.req("POST", "/api/extract", {"size": 250})
        self.assertEqual(s, 409); self.assertEqual(err["error"]["code"], "stale_batches")
        s, _, r = self.req("POST", "/api/remap", {"size": 250})
        self.assertEqual(s, 200)
        self.assertTrue(os.path.isdir(os.path.join(self.d.game, "kotoba-work", "batches-old-1")))

    def test_cli_ui_help(self):
        from kotoba_forge.cli import build_parser
        args = build_parser().parse_args(["ui", "--port", "0", "--no-browser"])
        self.assertEqual(args.port, 0); self.assertTrue(args.no_browser)


if __name__ == "__main__":
    unittest.main()
