"""KF-206: shared alignment and QA correctness.

Audit R17 (zh batch without "jp" silently mis-assigned after a game
update), R19 (QA rejected a harmless reorder that backfill accepted),
R20 (stale "jp" passed QA and was silently skipped), R21 ("zh": null
traceback), R22 (any *.json in the batch dir treated as a batch), R23
(dropped \\G, \\. \\| \\! \\> \\< \\$ not detected), R24 (middle dot and
\\c vs \\C false positives).
"""
import os
import unittest

import _helpers as h
from kotoba_forge import align, backfill, chunk, qa


def E(i, jp, **kw):
    return {"id": i, "kind": kw.pop("kind", "text"), "jp": jp, "refs": 1,
            "first_ref": kw.pop("first_ref", "x"), **kw}


def codes(src, zh):
    return [f[1] for f in qa.findings([("batch-001.json", src, zh)])]


def check_one(jp, zh, **kw):
    errors, _ = qa.check_pairs([("b.json", [E("T1", jp, **kw)],
                                 [E("T1", jp, zh=zh, **kw)])])
    return errors


class AlignTest(unittest.TestCase):
    def test_r19_reorder_is_info_only(self):
        src = [E("T1", "あ"), E("T2", "い")]
        zh = [E("T2", "い", zh="b"), E("T1", "あ", zh="a")]
        self.assertEqual(codes(src, zh), ["QA-009"])
        errors, warnings = qa.check_pairs([("batch-001.json", src, zh)])
        self.assertEqual(errors, [])

    def test_r20_stale_jp_is_an_error_and_skipped(self):
        src = [E("T1", "あ")]
        zh = [E("T1", "あ（旧）", zh="a")]
        self.assertIn("QA-007", codes(src, zh))
        res = align.align(src, zh)
        self.assertEqual((res.pairs, res.rejected), ([], 1))

    def test_r17_missing_jp_is_an_error_and_skipped(self):
        src = [E("T1", "あ")]
        zh = [{"id": "T1", "zh": "a"}]
        self.assertIn("QA-006", codes(src, zh))
        self.assertEqual(align.align(src, zh).rejected, 1)

    def test_r21_non_string_zh(self):
        for bad in (None, 3, ["a"]):
            with self.subTest(zh=bad):
                c = codes([E("T1", "あ")], [E("T1", "あ", zh=bad)])
                self.assertIn("QA-003", c)

    def test_duplicates_unknown_missing_malformed(self):
        src = [E("T1", "あ"), E("T2", "い"), E("T3", "う")]
        zh = [E("T1", "あ", zh="a"), E("T1", "あ", zh="a2"),
              E("T9", "?", zh="?"), "junk", {"zh": "no id"}]
        c = codes(src, zh)
        for want in ("QA-004", "QA-005", "QA-003", "QA-008"):
            self.assertIn(want, c)
        res = align.align(src, zh)
        self.assertEqual(res.pairs, [])
        self.assertEqual(res.rejected, 5)
        self.assertEqual(res.untranslated, 3)

    def test_duplicate_source_id(self):
        c = codes([E("T1", "あ"), E("T1", "い")], [E("T1", "あ", zh="a")])
        self.assertIn("QA-004", c)

    def test_empty_translation(self):
        self.assertIn("QA-010", codes([E("T1", "あ")], [E("T1", "あ", zh=" ")]))
        self.assertIn("QA-010", codes([E("T1", "あ")], [E("T1", "あ")]))

    def test_not_a_list(self):
        self.assertIn("QA-003", codes({"a": 1}, []))
        self.assertIn("QA-003", codes([E("T1", "あ")], {"a": 1}))


class ControlCodeTest(unittest.TestCase):
    def test_r23_bracketless_codes_detected(self):
        for jp, zh in (("100\\Gです", "100"), ("待って\\.\\.\\|\\!", "等等"),
                       ("\\>速い\\<", "快"), ("\\$所持金", "持有金"),
                       ("\\^次へ", "下一个"), ("\\{大\\}", "大")):
            with self.subTest(jp=jp):
                self.assertTrue(any("QA-011" in e for e in check_one(jp, zh)))

    def test_all_mz_default_codes_conserved_ok(self):
        jp = ("\\V[1]\\N[2]\\P[1]\\C[3]\\I[64]\\PX[10]\\PY[4]\\FS[28]\\G"
              "\\{\\}\\\\\\$\\.\\|\\!\\>\\<\\^ です")
        self.assertEqual(check_one(jp, jp.replace("です", "是")), [])

    def test_r24_letter_case_is_not_a_difference(self):
        self.assertEqual(check_one("\\c[2]赤\\v[1]", "\\C[2]红\\V[1]"), [])

    def test_parameter_change_is_reported(self):
        e = check_one("\\C[2]赤", "\\C[3]红")
        self.assertTrue(any("QA-011" in x for x in e), e)

    def test_escaped_backslash_is_not_a_variable(self):
        c = qa.control_codes("\\\\V[1]")
        self.assertEqual(c, {"\\\\": 1})
        # dropping the escaped backslash changes the meaning: reported
        self.assertTrue(check_one("\\\\V[1]", "\\V[1]"))

    def test_tokenizer(self):
        self.assertEqual(qa.control_codes("\\Gold"), {"\\GOLD": 1})
        self.assertEqual(qa.control_codes("a\\FS[28]b\\fs[28]"), {"\\FS[28]": 2})
        self.assertEqual(qa.control_codes("end\\"), {"\\": 1})
        self.assertEqual(qa.control_codes("\\n[1]は\\N[1]"), {"\\N[1]": 2})
        self.assertEqual(qa.control_codes("\\XY[7]"), {"\\XY[7]": 1})

    def test_r24_middle_dot_not_residual_kana(self):
        self.assertEqual(check_one("アーサー・ペン", "亚瑟・潘"), [])
        e = check_one("ポーション", "ポー药")
        self.assertTrue(any("QA-013" in x for x in e))
        e = check_one("ﾎﾟｰｼｮﾝ", "ﾎﾟ药")
        self.assertTrue(any("QA-013" in x for x in e))

    def test_plugin_kind_exempt_from_kana(self):
        self.assertEqual(check_one("みせぬし", "みせぬし", kind="plugin",
                                   first_ref="Map001.json:ev1p0:pluginmv"), [])


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf206-")

    def tearDown(self):
        self.p.cleanup()

    def qa(self):
        return h.run_cli(["qa", "--src-dir", self.p.batches, "--zh-dir",
                          self.p.batches])

    def test_r22_only_batch_files_are_read(self):
        self.p.write_batches()
        h.write_json(self.p.entries(), os.path.join(self.p.batches, "entries.json"))
        h.write_json([], os.path.join(self.p.batches, "batch-001-ja.json"))
        code, out, err = self.qa()
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("entries.json", out)

    def test_orphan_translation_file(self):
        self.p.write_batches()
        h.write_json([E("T1", "あ", zh="a")],
                     os.path.join(self.p.batches, "batch-007-zh.json"))
        code, out, _ = self.qa()
        self.assertEqual(code, 1)
        self.assertIn("QA-002 batch-007-zh.json", out)

    def test_unreadable_batch_is_input_error(self):
        self.p.write_batches()
        with open(os.path.join(self.p.batches, "batch-001-zh.json"), "w",
                  encoding="utf-8") as f:
            f.write("[{")
        code, out, err = self.qa()
        self.assertEqual(code, 3)
        self.assertNotIn("Traceback", err)

    def test_r21_cli_no_traceback(self):
        self.p.write_batches(mutate=lambda zh: [dict(zh[0], zh=None)] + zh[1:])
        code, out, err = self.qa()
        self.assertEqual(code, 1)
        self.assertIn("QA-003", out)
        self.assertNotIn("Traceback", err)

    def test_r17_after_game_update_nothing_is_misassigned(self):
        _src, zh = self.p.write_batches()
        h.write_json([{"id": e["id"], "zh": e["zh"]} for e in zh],
                     os.path.join(self.p.batches, "batch-001-zh.json"))
        items = h.read_json(os.path.join(self.p.data, "Items.json"))
        items.append({"id": 3, "name": "銅の盾", "description": "", "note": ""})
        h.write_json(items, os.path.join(self.p.data, "Items.json"))
        new_src = chunk.make_batches(self.p.entries())[0]
        h.write_json(new_src, os.path.join(self.p.batches, "batch-001.json"))
        d, stats = backfill.load_dictionary(self.p.batches)
        self.assertEqual(d, {})
        self.assertEqual(stats["skipped"], len(zh))
        code, out, _ = self.qa()
        self.assertEqual(code, 1)
        self.assertIn("QA-006", out)

    def test_r19_reordered_batch_passes_qa_and_backfill(self):
        self.p.write_batches(mutate=lambda zh: list(reversed(zh)))
        code, out, _ = self.qa()
        self.assertEqual(code, 0, out)
        self.assertIn("INFO  QA-009", out)
        d, stats = backfill.load_dictionary(self.p.batches)
        self.assertEqual(stats["skipped"], 0)


if __name__ == "__main__":
    unittest.main()
