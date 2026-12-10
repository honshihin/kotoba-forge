"""v0.2 regression tests: MV 356, plugins.js wiring, id-aligned
dictionary, script-operand patch tables, dry-run, qa real-newline
width, and the kotoba.toml one-command flow."""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kotoba_forge import backfill, extract, flow, qa  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEMO = os.path.join(ROOT, "demo")
TRANS = json.load(open(os.path.join(
    DEMO, "expected", "translations.json"), encoding="utf-8"))


def write_batches(bdir, entries_with_zh):
    os.makedirs(bdir, exist_ok=True)
    src = [{k: e[k] for k in ("id", "kind", "jp", "refs", "first_ref")}
           for e in entries_with_zh]
    json.dump(src, open(os.path.join(bdir, "batch-001.json"), "w",
                        encoding="utf-8"), ensure_ascii=False)
    json.dump(entries_with_zh,
              open(os.path.join(bdir, "batch-001-zh.json"), "w",
                   encoding="utf-8"), ensure_ascii=False)


class V02Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kotoba-v02-")
        self.proj = os.path.join(self.tmp, "proj")
        shutil.copytree(os.path.join(DEMO, "data"),
                        os.path.join(self.proj, "data"))
        shutil.copytree(os.path.join(DEMO, "js"),
                        os.path.join(self.proj, "js"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def full_entries(self):
        return extract.extract_dir(
            os.path.join(self.proj, "data"),
            plugins_js=os.path.join(self.proj, "js", "plugins.js"))

    def test_mv356_extracted_and_backfilled(self):
        entries = self.full_entries()
        by_jp = {e["jp"]: e for e in entries}
        self.assertIn("今日もいい天気だね。", by_jp)
        locs = " ".join(by_jp["今日もいい天気だね。"]["locations"])
        self.assertIn("pluginmv", locs)

    def test_plugins_js_strings_extracted(self):
        jps = {e["jp"] for e in self.full_entries()}
        self.assertIn("いらっしゃい！", jps)
        # v0.2.1 (KF-203): plugin descriptions are editor-only and were
        # never written back, so they are no longer extracted.
        self.assertNotIn("挨拶プラグイン", jps)

    def test_plugins_js_patched_by_backfill(self):
        from kotoba_forge import chunk
        entries = self.full_entries()
        batches = chunk.make_batches(entries, size=250)[0]
        zh = [{**e, "zh": TRANS[e["jp"]]} for e in batches]
        bdir = os.path.join(self.tmp, "batches")
        write_batches(bdir, zh)
        dictionary, _ = backfill.load_dictionary(bdir)
        out = os.path.join(self.tmp, "build", "data")
        stats = backfill.backfill_dir(
            os.path.join(self.proj, "data"), out, dictionary)
        self.assertIn("DemoGreeting", stats["plugins_patched"])
        patched = open(os.path.join(self.tmp, "build", "js", "plugins.js"),
                       encoding="utf-8").read()
        self.assertIn("欢迎光临！", patched)
        # MV 356: command token kept, tail translated
        m = json.load(open(os.path.join(out, "Map001.json"),
                           encoding="utf-8"))
        c356 = [c for c in m["events"][1]["pages"][0]["list"]
                if c["code"] == 356][0]
        self.assertEqual(c356["parameters"][0],
                         "WeatherGreet 今天天气也很好呢。")

    def test_dictionary_aligns_by_id_not_position(self):
        bdir = os.path.join(self.tmp, "b2")
        src = [{"id": "T00001", "kind": "text", "jp": "りんご",
                "refs": 1, "first_ref": "x"},
               {"id": "T00002", "kind": "text", "jp": "みかん",
                "refs": 1, "first_ref": "y"}]
        zh = [{"id": "T00002", "kind": "text", "jp": "みかん",
               "zh": "橘子", "refs": 1, "first_ref": "y"},
              {"id": "T00001", "kind": "text", "jp": "りんご",
               "zh": "苹果", "refs": 1, "first_ref": "x"},
              {"id": "T99999", "kind": "text", "jp": "?",
               "zh": "?", "refs": 1, "first_ref": "z"}]
        os.makedirs(bdir)
        json.dump(src, open(os.path.join(bdir, "batch-001.json"), "w",
                            encoding="utf-8"), ensure_ascii=False)
        json.dump(zh, open(os.path.join(bdir, "batch-001-zh.json"), "w",
                           encoding="utf-8"), ensure_ascii=False)
        d, stats = backfill.load_dictionary(bdir)
        self.assertEqual(d, {"りんご": "苹果", "みかん": "橘子"})
        self.assertEqual(stats["skipped"], 1)

    def test_script_operand_patch_tables(self):
        out = os.path.join(self.tmp, "build2", "data")
        tables = {"script_operands": {"村口でりんごを買おう！": "在村口买苹果吧！"}}
        stats = backfill.backfill_dir(
            os.path.join(self.proj, "data"), out, {}, patch_tables=tables)
        self.assertEqual(stats["script_operands"], 1)
        m = json.load(open(os.path.join(out, "Map001.json"),
                           encoding="utf-8"))
        c122 = [c for c in m["events"][1]["pages"][0]["list"]
                if c["code"] == 122][0]
        self.assertIn("在村口买苹果吧！", c122["parameters"][4])

    def test_dry_run_writes_nothing(self):
        out = os.path.join(self.tmp, "build3", "data")
        stats = backfill.backfill_dir(
            os.path.join(self.proj, "data"), out,
            {"りんご": "苹果"}, dry_run=True)
        self.assertGreater(stats["replaced"], 0)
        self.assertFalse(os.path.exists(out))

    def test_qa_width_splits_real_newlines(self):
        long_line = "あ" * 40  # width 80 per line; 160 if not split
        pairs = [("batch-001.json",
                  [{"id": "T00001", "kind": "text", "jp": "x",
                    "refs": 1, "first_ref": "x"}],
                  [{"id": "T00001", "kind": "text", "jp": "x",
                    "zh": long_line + "\n" + long_line,
                    "refs": 1, "first_ref": "x"}])]
        _, warnings = qa.check_pairs(pairs, max_width=104)
        self.assertFalse(any("overflow" in w for w in warnings),
                         f"real newline must reset width: {warnings}")

    def test_flow_run_end_to_end(self):
        work = os.path.join(self.tmp, "flowproj")
        os.makedirs(work)
        cfg = os.path.join(work, "kotoba.toml")
        with open(cfg, "w", encoding="utf-8") as f:
            f.write(f'src_data = "{os.path.join(self.proj, "data")}"\n'
                    f'batches = "{os.path.join(work, "batches")}"\n'
                    f'build_data = "{os.path.join(work, "build", "data")}"\n'
                    f'extract_out = "{os.path.join(work, "entries.json")}"\n')
        args = types.SimpleNamespace(config=cfg, dry_run=False)
        self.assertEqual(flow.run_pipeline(args), 0)  # stops after chunk
        # simulate the translator filling the batch
        from kotoba_forge import chunk  # noqa
        bdir = os.path.join(work, "batches")
        src = json.load(open(os.path.join(bdir, "batch-001.json"),
                             encoding="utf-8"))
        zh = [{**e, "zh": TRANS[e["jp"]]} for e in src
              if e["jp"] in TRANS]
        self.assertEqual(len(zh), len(src))
        json.dump(zh, open(os.path.join(bdir, "batch-001-zh.json"), "w",
                           encoding="utf-8"), ensure_ascii=False)
        self.assertEqual(flow.run_pipeline(args), 0)
        actors = json.load(open(os.path.join(
            work, "build", "data", "Actors.json"), encoding="utf-8"))
        self.assertEqual(actors[1]["name"], "勇者")


if __name__ == "__main__":
    unittest.main()
