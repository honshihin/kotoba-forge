"""KF-204: collision protection for plugin slots, MZ 357 struct
descent, MV 356 classified as plugin.

Audit R08 (356 tail translated through a same-text actor name), R09
(357 argument outside the 10-key list translated the same way) and R10
(357 struct argument extracted whole; broken JSON passed QA).
"""
import json
import os
import unittest

import _helpers as h
from kotoba_forge import backfill, chunk, qa


def cmd(code, params, indent=0):
    return {"code": code, "indent": indent, "parameters": params}


class PluginSlotTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf204-")
        self.map = os.path.join(self.p.data, "Map001.json")
        self.out = os.path.join(self.p.tmp, "build", "data")

    def tearDown(self):
        self.p.cleanup()

    def insert(self, *cmds):
        m = h.read_json(self.map)
        m["events"][1]["pages"][0]["list"][0:0] = list(cmds)
        h.write_json(m, self.map)

    def build_cmds(self, dictionary):
        stats = h.quiet(backfill.backfill_dir, self.p.data, self.out, dictionary)
        m = h.read_json(os.path.join(self.out, "Map001.json"))
        return stats, m["events"][1]["pages"][0]["list"]

    def full_dictionary(self, extra=None):
        d = {e["jp"]: h.TRANS.get(e["jp"], "译" + e["jp"])
             for e in self.p.entries()}
        d.update(extra or {})
        return d

    def test_r08_mv356_tail_same_as_actor_name_kept(self):
        self.insert(cmd(356, ["ShowEventLabel みせぬし"]))
        stats, cmds = self.build_cmds(self.full_dictionary())
        self.assertEqual(cmds[0]["parameters"][0], "ShowEventLabel みせぬし")
        self.assertGreaterEqual(stats["kept_collision"], 1)
        actors = h.read_json(os.path.join(self.out, "Actors.json"))
        self.assertEqual(actors[2]["name"], "店主")  # text slot translated

    def test_r08_unique_356_tail_is_kind_plugin(self):
        self.insert(cmd(356, ["PopupLabel 宝箱"]))
        batch = chunk.make_batches(self.p.entries())[0]
        kinds = {e["jp"]: e["kind"] for e in batch}
        self.assertEqual(kinds["宝箱"], "plugin")
        self.assertEqual(kinds["今日もいい天気だね。"], "plugin")

    def test_r09_mz357_unknown_key_same_as_actor_name_kept(self):
        self.insert(cmd(357, ["SomePlugin", "Jump", "", {"EventName": "みせぬし"}]))
        stats, cmds = self.build_cmds(self.full_dictionary())
        self.assertEqual(cmds[0]["parameters"][3]["EventName"], "みせぬし")
        self.assertGreaterEqual(stats["kept_collision"], 1)

    def test_plugin_only_text_still_translated(self):
        stats, cmds = self.build_cmds(self.full_dictionary())
        c357 = [c for c in cmds if c["code"] == 357][0]
        self.assertEqual(c357["parameters"][3]["Text"], "今天天气也很好呢。")
        c356 = [c for c in cmds if c["code"] == 356][0]
        self.assertEqual(c356["parameters"][0], "WeatherGreet 今天天气也很好呢。")

    def test_plugins_js_value_same_as_dialogue_kept(self):
        js = h.read_text(self.p.plugins_js).replace(
            '"text":"いらっしゃい！"', '"text":"また来てね。"')
        with open(self.p.plugins_js, "w", encoding="utf-8") as f:
            f.write(js)
        stats = h.quiet(backfill.backfill_dir, self.p.data, self.out,
                        self.full_dictionary())
        out = h.read_text(os.path.join(self.p.tmp, "build", "js", "plugins.js"))
        self.assertIn('"text":"また来てね。"', out)
        self.assertGreaterEqual(stats["kept_collision"], 1)

    def test_r10_struct_argument_walked_leaf_by_leaf(self):
        struct = json.dumps({"text": "こんにちは", "face": "Actor1",
                             "list": json.dumps(["はい", "いいえ"],
                                                ensure_ascii=False)},
                            ensure_ascii=False)
        self.insert(cmd(357, ["SomePlugin", "Say", "", {"Message": struct}]))
        jps = {e["jp"] for e in self.p.entries()}
        self.assertNotIn(struct, jps)
        self.assertTrue({"こんにちは", "はい", "いいえ"} <= jps)
        stats, cmds = self.build_cmds(self.full_dictionary(
            {"こんにちは": "你好", "はい": "是", "いいえ": "否",
             # an old-style whole-struct translation with broken quotes
             struct: "{“text”:“你好”}"}))
        msg = json.loads(cmds[0]["parameters"][3]["Message"])
        self.assertEqual(msg["text"], "你好")
        self.assertEqual(msg["face"], "Actor1")
        self.assertEqual(json.loads(msg["list"]), ["是", "否"])

    def test_r10_qa_rejects_broken_json_translation(self):
        struct = '{"text":"こんにちは"}'
        pairs = [("batch-001.json",
                  [{"id": "T00001", "kind": "plugin", "jp": struct,
                    "refs": 1, "first_ref": "x:plugin.Message"}],
                  [{"id": "T00001", "kind": "plugin", "jp": struct,
                    "zh": "{“text”:“你好”}", "refs": 1,
                    "first_ref": "x:plugin.Message"}])]
        errors, _ = qa.check_pairs(pairs)
        self.assertTrue(any("JSON" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
