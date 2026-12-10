"""KF-208: `kotoba remap` carries translations over after a game update.

Audit R16 (positional T ids: one inserted item renumbered 14 of 26
entries) and D-02 (old batch without "jp" must not be trusted).
"""
import os
import unittest

import _helpers as h
from kotoba_forge import backfill, chunk, qa


class RemapTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf208-")
        self.old_src, self.old_zh = self.p.write_batches()
        self.new = os.path.join(self.p.tmp, "batches-new")
        self.out = os.path.join(self.p.tmp, "batches-remapped")

    def tearDown(self):
        self.p.cleanup()

    def update_game(self):
        items = os.path.join(self.p.data, "Items.json")
        data = h.read_json(items)
        data.insert(2, {"id": 9, "name": "銅の盾", "description": "",
                        "note": ""})
        h.write_json(data, items)
        made = chunk.make_batches(self.p.entries())
        for n, b in enumerate(made, 1):
            h.write_json(b, os.path.join(self.new, f"batch-{n:03d}.json"))
        return made

    def remap(self, old=None, out=None):
        return h.run_cli(["remap", "--old", old or self.p.batches,
                          "--new", self.new, "--out", out or self.out])

    def test_r16_all_translations_carried_after_insert(self):
        made = self.update_game()
        old_ids = {e["jp"]: e["id"] for e in self.old_src}
        new_ids = {e["jp"]: e["id"] for e in made[0]}
        moved = sum(1 for jp, i in old_ids.items() if new_ids.get(jp) != i)
        self.assertGreater(moved, 0, "the fixture must actually shift ids")
        code, out, err = self.remap()
        self.assertEqual(code, 0, out + err)
        self.assertIn(f"carried over: {len(self.old_src)}", out)
        self.assertIn("new, untranslated: 1", out)
        self.assertIn("dropped (text no longer in the game): 0", out)
        zh = h.read_json(os.path.join(self.out, "batch-001-zh.json"))
        by_jp = {e["jp"]: e for e in zh}
        for e in self.old_zh:
            self.assertEqual(by_jp[e["jp"]]["zh"], e["zh"])
        self.assertEqual(by_jp["銅の盾"]["zh"], "")
        self.assertEqual(h.read_json(os.path.join(self.out, "batch-001.json")),
                         made[0])
        # QA flags exactly the one new entry; backfill uses the rest
        errors, _ = qa.check_pairs(qa.load_pairs(self.out, self.out))
        self.assertEqual(len(errors), 1)
        self.assertIn("QA-010", errors[0])
        d, stats = backfill.load_dictionary(self.out)
        self.assertEqual(stats["skipped"], 0)
        self.assertEqual(stats["aligned"], len(self.old_src))

    def test_dropped_text_is_reported(self):
        actors = os.path.join(self.p.data, "Actors.json")
        data = h.read_json(actors)
        data[1]["nickname"] = "旅の少年"
        h.write_json(data, actors)
        made = chunk.make_batches(self.p.entries())
        h.write_json(made[0], os.path.join(self.new, "batch-001.json"))
        code, out, _ = self.remap()
        self.assertEqual(code, 0)
        dropped = h.read_json(os.path.join(self.out, "remap-dropped.json"))
        self.assertEqual(dropped, [{"jp": "村口の少年", "zh": "村口少年"}])

    def test_old_entries_without_jp_refused(self):
        h.write_json([{"id": e["id"], "zh": e["zh"]} for e in self.old_zh],
                     os.path.join(self.p.batches, "batch-001-zh.json"))
        self.update_game()
        code, out, _ = self.remap()
        self.assertEqual(code, 1)
        self.assertIn("remap refused", out)
        self.assertFalse(os.path.exists(self.out))

    def test_uses_the_text_recorded_in_the_translation(self):
        """Old source batch already regenerated (stale ids): the -zh
        file's own jp still identifies each translation correctly."""
        self.update_game()
        h.write_json(chunk.make_batches(self.p.entries())[0],
                     os.path.join(self.p.batches, "batch-001.json"))
        code, out, _ = self.remap()
        self.assertEqual(code, 0, out)
        zh = {e["jp"]: e["zh"] for e in
              h.read_json(os.path.join(self.out, "batch-001-zh.json"))}
        self.assertEqual(zh["ゆうしゃ"], "勇者")
        self.assertEqual(zh["木の剣"], "木剑")

    def test_output_must_be_separate_and_empty(self):
        self.update_game()
        for out in (self.p.batches, self.new,
                    os.path.join(self.p.batches, "sub")):
            with self.subTest(out=out):
                before = h.snapshot(self.p.tmp)
                code, _, err = self.remap(out=out)
                self.assertEqual(code, 4, err)
                self.assertEqual(h.snapshot(self.p.tmp), before)
        os.makedirs(self.out)
        h.write_json([], os.path.join(self.out, "batch-001.json"))
        code, _, err = self.remap()
        self.assertEqual(code, 4)
        self.assertIn("already contains batch files", err)

    def test_notes_carried(self):
        self.p.write_batches(mutate=lambda zh: [dict(zh[0], note="确认过")]
                             + zh[1:])
        self.update_game()
        code, _, _ = self.remap()
        self.assertEqual(code, 0)
        zh = h.read_json(os.path.join(self.out, "batch-001-zh.json"))
        self.assertIn("确认过", [e.get("note") for e in zh])


if __name__ == "__main__":
    unittest.main()
