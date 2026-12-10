"""KF-205: extraction coverage.

Audit R11 (System.json full recursion extracted asset names, switch and
variable names), R12 (unknown data file walked), R13 (States
message3/4 missing), R15 (half-width katakana not detected) and the
UTF-8 BOM part of R03 / A-04.
"""
import os
import unittest

import _helpers as h
from kotoba_forge import backfill, walker

BOM = b"\xef\xbb\xbf"


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf205-")
        self.out = os.path.join(self.p.tmp, "build", "data")

    def tearDown(self):
        self.p.cleanup()

    def locs(self):
        return {loc: e["jp"] for e in self.p.entries() for loc in e["locations"]}

    def jps(self):
        return {e["jp"] for e in self.p.entries()}

    def backfill(self, d):
        return h.quiet(backfill.backfill_dir, self.p.data, self.out, d)

    def test_r11_system_whitelist(self):
        locs = self.locs()
        sys_locs = sorted(l for l in locs if l.startswith("System.json:"))
        self.assertEqual(sys_locs, sorted([
            # currencyUnit "Ｇ" is walked but has no Japanese characters
            "System.json:gameTitle",
            "System.json:elements[1]", "System.json:elements[2]",
            "System.json:skillTypes[1]", "System.json:weaponTypes[1]",
            "System.json:armorTypes[1]", "System.json:equipTypes[1]",
            "System.json:terms.basic[0]", "System.json:terms.basic[1]",
            "System.json:terms.commands[0]", "System.json:terms.commands[1]",
            "System.json:terms.params[0]",
            "System.json:terms.messages.obtainItem"]))
        jps = self.jps()
        for not_text in ("りんご購入済み", "所持りんご数", "村の朝"):
            self.assertNotIn(not_text, jps)

    def test_r11_system_non_text_never_backfilled(self):
        self.backfill({"りんご購入済み": "X", "所持りんご数": "Y", "村の朝": "Z",
                       "レベル": "等级"})
        sys_out = h.read_json(os.path.join(self.out, "System.json"))
        self.assertEqual(sys_out["switches"][1], "りんご購入済み")
        self.assertEqual(sys_out["variables"][1], "所持りんご数")
        self.assertEqual(sys_out["titleBgm"]["name"], "村の朝")
        self.assertEqual(sys_out["terms"]["basic"][0], "等级")

    def test_r12_unknown_data_file_skipped_reported_and_copied(self):
        path = os.path.join(self.p.data, "QuestData.json")
        h.write_json({"quests": [{"key": "りんご探し", "title": "りんごを探せ"}]},
                     path)
        before = h.read_bytes(path)
        self.assertFalse({"りんご探し", "りんごを探せ"} & self.jps())
        report = {}
        from kotoba_forge import extract
        extract.extract_dir(self.p.data, report=report)
        self.assertEqual(report["skipped_data_files"], ["QuestData.json"])
        code, _, err = h.run_cli(["extract", "--src", self.p.data, "--out",
                                  os.path.join(self.p.tmp, "e.json")])
        self.assertEqual(code, 0)
        self.assertIn("QuestData.json", err)
        stats = self.backfill({"りんご探し": "X", "りんごを探せ": "Y"})
        self.assertEqual(stats["unknown_data_files"], ["QuestData.json"])
        self.assertEqual(h.read_bytes(os.path.join(self.out, "QuestData.json")),
                         before)

    def test_r13_states_message3_and_4(self):
        h.write_json([None, {"id": 1, "name": "毒", "message1": "は毒にかかった！",
                             "message2": "に毒をかけた！",
                             "message3": "は毒に苦しんでいる！",
                             "message4": "の毒が消えた！", "note": "<毒>"}],
                     os.path.join(self.p.data, "States.json"))
        jps = self.jps()
        for t in ("は毒に苦しんでいる！", "の毒が消えた！"):
            self.assertIn(t, jps)
        self.assertNotIn("<毒>", jps)

    def test_r15_wider_japanese_detection(self):
        h.write_json([None, {"id": 1, "name": "ﾎﾟｰｼｮﾝ", "description": "㐂",
                             "note": ""},
                      {"id": 2, "name": "々", "description": "Plain ASCII",
                       "note": ""}],
                     os.path.join(self.p.data, "Items.json"))
        jps = self.jps()
        self.assertTrue({"ﾎﾟｰｼｮﾝ", "㐂", "々"} <= jps)
        self.assertNotIn("Plain ASCII", jps)

    def test_bom_read_and_kept_per_file(self):
        items = os.path.join(self.p.data, "Items.json")
        actors = os.path.join(self.p.data, "Actors.json")
        common = os.path.join(self.p.data, "CommonEvents.json")
        for path in (items, common):
            data = h.read_bytes(path)
            with open(path, "wb") as f:
                f.write(BOM + data)
        self.assertIn("木の剣", self.jps())
        self.backfill({"木の剣": "木剑", "ゆうしゃ": "勇者"})
        out_items = h.read_bytes(os.path.join(self.out, "Items.json"))
        self.assertTrue(out_items.startswith(BOM))            # changed, BOM kept
        self.assertIn("木剑", out_items.decode("utf-8-sig"))
        self.assertEqual(h.read_bytes(os.path.join(self.out, "CommonEvents.json")),
                         h.read_bytes(common))                 # unchanged copy
        self.assertFalse(h.read_bytes(os.path.join(self.out, "Actors.json"))
                         .startswith(BOM))                     # none added
        self.assertFalse(h.read_bytes(actors).startswith(BOM))

    def test_batches_with_bom_are_read(self):
        self.p.write_batches()
        for n in ("batch-001.json", "batch-001-zh.json"):
            p = os.path.join(self.p.batches, n)
            data = h.read_bytes(p)
            with open(p, "wb") as f:
                f.write(BOM + data)
        d, stats = backfill.load_dictionary(self.p.batches)
        self.assertEqual(stats["skipped"], 0)
        self.assertEqual(d["ゆうしゃ"], "勇者")

    def test_classify_data_file(self):
        c = walker.classify_data_file
        self.assertEqual(c("System.json"), "system")
        self.assertEqual(c("Map007.json"), "map")
        self.assertEqual(c("MAP007.JSON"), "map")
        self.assertEqual(c("MapInfos.json"), "database")
        self.assertEqual(c("actors.json"), "database")
        self.assertIsNone(c("Map7.json"))
        self.assertIsNone(c("QuestData.json"))
        self.assertIsNone(c("plugins.json"))


if __name__ == "__main__":
    unittest.main()
