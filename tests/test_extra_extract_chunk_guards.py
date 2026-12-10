"""v0.2.1 extra: standalone `extract` and `chunk` path safety.

* extract --out must not land in the source data/, js/, img/, audio/;
* chunk must not overwrite the extract file it is reading.
"""
import os
import unittest

import _helpers as h


class ExtractChunkGuardTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-extra-")
        os.makedirs(os.path.join(self.p.game, "img"))

    def tearDown(self):
        self.p.cleanup()

    def test_extract_out_into_protected_subtrees_refused(self):
        for sub in ("data", "js", "img", "audio"):
            with self.subTest(sub=sub):
                out = os.path.join(self.p.game, sub, "entries.json")
                before = h.snapshot(self.p.tmp)
                code, _, err = h.run_cli(["extract", "--src", self.p.data,
                                          "--out", out])
                self.assertEqual(code, 4, err)
                self.assertIn("extract output file", err)
                self.assertEqual(h.snapshot(self.p.tmp), before)

    def test_extract_out_via_dotdot_refused(self):
        out = os.path.join(self.p.game, "work", "..", "data", "System.json")
        before = h.read_bytes(os.path.join(self.p.data, "System.json"))
        code, _, _ = h.run_cli(["extract", "--src", self.p.data, "--out", out])
        self.assertEqual(code, 4)
        self.assertEqual(h.read_bytes(os.path.join(self.p.data, "System.json")),
                         before)

    def test_extract_out_in_project_root_is_fine(self):
        out = os.path.join(self.p.game, "work", "entries.json")
        code, _, err = h.run_cli(["extract", "--src", self.p.data, "--out", out])
        self.assertEqual(code, 0, err)

    def test_chunk_does_not_overwrite_its_input(self):
        bdir = os.path.join(self.p.tmp, "b")
        entries = os.path.join(bdir, "batch-001.json")
        h.write_json(self.p.entries(), entries)
        before = h.snapshot(self.p.tmp)
        code, _, err = h.run_cli(["chunk", "--extract", entries,
                                  "--out-dir", bdir])
        self.assertEqual(code, 4, err)
        self.assertIn("would overwrite an input file", err)
        self.assertEqual(h.snapshot(self.p.tmp), before)

    def test_chunk_input_elsewhere_in_out_dir_is_fine(self):
        bdir = os.path.join(self.p.tmp, "b")
        entries = os.path.join(bdir, "entries.json")
        h.write_json(self.p.entries(), entries)
        code, out, err = h.run_cli(["chunk", "--extract", entries,
                                    "--out-dir", bdir])
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.isfile(os.path.join(bdir, "batch-001.json")))

    def test_chunk_bad_input_exit_3(self):
        bad = os.path.join(self.p.tmp, "e.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{")
        code, _, err = h.run_cli(["chunk", "--extract", bad, "--out-dir",
                                  os.path.join(self.p.tmp, "b")])
        self.assertEqual(code, 3, err)


if __name__ == "__main__":
    unittest.main()
