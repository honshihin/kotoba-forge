import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kotoba_forge import backfill, chunk, extract, qa  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEMO_DATA = os.path.join(ROOT, "demo", "data")
TRANS = json.load(open(os.path.join(
    ROOT, "demo", "expected", "translations.json"), encoding="utf-8"))


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kotoba-test-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_golden_pipeline(self):
        entries = extract.extract_dir(DEMO_DATA)
        self.assertGreaterEqual(len(entries), 20)
        batches = chunk.make_batches(entries, size=250)
        self.assertEqual(len(batches), 1)
        src = batches[0]
        zh = []
        for e in src:
            self.assertIn(e["jp"], TRANS, f"no demo translation for {e['jp']}")
            zh.append({**e, "zh": TRANS[e["jp"]]})
        bdir = os.path.join(self.tmp, "batches")
        os.makedirs(bdir)
        json.dump(src, open(os.path.join(bdir, "batch-001.json"), "w",
                            encoding="utf-8"), ensure_ascii=False)
        json.dump(zh, open(os.path.join(bdir, "batch-001-zh.json"), "w",
                           encoding="utf-8"), ensure_ascii=False)
        errors, warnings = qa.check_pairs(qa.load_pairs(bdir, bdir))
        self.assertEqual(errors, [], f"qa errors: {errors}")
        out = os.path.join(self.tmp, "build")
        dictionary, align = backfill.load_dictionary(bdir)
        self.assertEqual(align["skipped"], 0)
        stats = backfill.backfill_dir(DEMO_DATA, out, dictionary)
        self.assertGreater(stats["replaced"], 15)
        actors = json.load(open(os.path.join(out, "Actors.json"),
                                encoding="utf-8"))
        self.assertEqual(actors[1]["name"], "勇者")
        self.assertEqual(actors[1]["note"], "<hero>")  # note never touched
        m = json.load(open(os.path.join(out, "Map001.json"), encoding="utf-8"))
        cmds = m["events"][1]["pages"][0]["list"]
        texts = [c["parameters"][0] for c in cmds if c["code"] == 401]
        self.assertIn("欢迎光临！苹果 3 Ｇ一个。", texts)
        plugin = [c for c in cmds if c["code"] == 357][0]["parameters"][3]
        self.assertEqual(plugin["Text"], "今天天气也很好呢。")
        # identifier parameter must survive untranslated
        self.assertEqual(plugin["TargetEventIdOrName"], "みせぬし")
        self.assertGreaterEqual(stats["kept_redline"], 1)

    def test_qa_catches_broken_control_codes(self):
        pairs = [("batch-001.json",
                  [{"id": "T00001", "kind": "text", "jp": "\\C[2]りんご",
                    "refs": 1, "first_ref": "x"}],
                  [{"id": "T00001", "kind": "text", "jp": "\\C[2]りんご",
                    "zh": "苹果", "refs": 1, "first_ref": "x"}])]
        errors, _ = qa.check_pairs(pairs)
        self.assertTrue(any("control codes" in e for e in errors))

    def test_plugins_js_roundtrip_patch(self):
        raw = open(os.path.join(ROOT, "demo", "js", "plugins.js"),
                   encoding="utf-8").read()
        new, patched, rt_fail = backfill.patch_plugins_js(
            raw, {"いらっしゃい！": "欢迎光临！"}, {"DemoGreeting"})
        self.assertEqual(rt_fail, [])
        self.assertEqual(patched, ["DemoGreeting"])
        self.assertIn("欢迎光临！", new)
        # out-of-scope plugin keeps its source text (two occurrences total,
        # one patched away, one untouched)
        self.assertEqual(new.count("いらっしゃい！"), 1)


if __name__ == "__main__":
    unittest.main()
