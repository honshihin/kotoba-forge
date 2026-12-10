"""KF-209: font-subset --text-file, fontTools hints, real subsetting.

The input-overwrite guard (audit R32) landed in KF-201 and is tested
in test_output_guard.FontGuardTest; it is re-checked here end to end.
Tests that need fontTools build a tiny font on the spot and are skipped
with a clear reason when fontTools is not installed.
"""
import os
import shutil
import subprocess
import tempfile
import types
import unittest

import _helpers as h
from kotoba_forge import font_subset

try:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont
    HAVE_FT = True
except ImportError:  # optional dependency
    HAVE_FT = False

NEED_FT = unittest.skipUnless(HAVE_FT, "fontTools not installed "
                              "(optional extra: kotoba-forge[fonts])")
CHARS = "a!苹果梨"


def make_font(path, chars=CHARS):
    names = [".notdef"] + [f"g{ord(c):04X}" for c in chars]
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({ord(c): f"g{ord(c):04X}" for c in chars})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((500, 0))
    pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({n: glyph for n in names})
    fb.setupHorizontalMetrics({n: (600, 0) for n in names})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "KFTest", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.save(path)


class FontSubsetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="kotoba-kf209-"))
        self.fonts = os.path.join(self.tmp, "fonts")
        os.makedirs(self.fonts)
        self.font = os.path.join(self.fonts, "KFTest.ttf")
        self.batches = os.path.join(self.tmp, "batches")
        h.write_json([{"id": "T00001", "jp": "りんご", "zh": "苹果"}],
                     os.path.join(self.batches, "batch-001-zh.json"))
        self.out = os.path.join(self.tmp, "build", "fonts")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_fs(self, *extra, out=None):
        return h.run_cli(["font-subset", "--batches", self.batches,
                          "--out-dir", out or self.out, "--font", self.font,
                          *extra])

    @NEED_FT
    def test_subset_keeps_used_glyphs_only(self):
        make_font(self.font)
        before = h.read_bytes(self.font)
        code, out, err = self.run_fs()
        self.assertEqual(code, 0, out + err)
        cmap = TTFont(os.path.join(self.out, "KFTest.ttf")).getBestCmap()
        self.assertIn(ord("苹"), cmap)
        self.assertIn(ord("果"), cmap)
        self.assertIn(ord("a"), cmap)        # BASE_CHARS
        self.assertNotIn(ord("梨"), cmap)    # unused
        self.assertEqual(h.read_bytes(self.font), before)
        self.assertFalse([n for n in os.listdir(self.out)
                          if n.endswith(".kotoba-tmp")])

    @NEED_FT
    def test_r32_out_dir_equal_to_font_dir_refused(self):
        make_font(self.font)
        before = h.snapshot(self.tmp)
        code, _, err = self.run_fs(out=self.fonts)
        self.assertEqual(code, 4, err)
        self.assertEqual(h.snapshot(self.tmp), before)

    @NEED_FT
    def test_broken_font_reports_and_leaves_no_output(self):
        with open(self.font, "wb") as f:
            f.write(b"not a font")
        code, _, err = self.run_fs()
        self.assertEqual(code, 1)
        self.assertIn("fontTools failed for KFTest.ttf", err)
        self.assertEqual(sorted(os.listdir(self.out)), ["charset.txt"])

    def test_charset_goes_through_a_text_file(self):
        with open(self.font, "wb") as f:
            f.write(b"x")
        seen = {}
        real_run, real_avail = subprocess.run, font_subset.fonttools_available

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            out = [a for a in cmd if a.startswith("--output-file=")][0]
            with open(out.split("=", 1)[1], "wb") as f:
                f.write(b"subset")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        font_subset.subprocess.run = fake_run
        font_subset.fonttools_available = lambda: True
        try:
            code, _, err = self.run_fs()
        finally:
            font_subset.subprocess.run = real_run
            font_subset.fonttools_available = real_avail
        self.assertEqual(code, 0, err)
        cmd = seen["cmd"]
        self.assertFalse(any(a.startswith("--text=") for a in cmd))
        tf = [a for a in cmd if a.startswith("--text-file=")][0].split("=", 1)[1]
        self.assertEqual(tf, os.path.join(self.out, "charset.txt"))
        self.assertIn("苹", h.read_text(tf))

    def test_missing_fonttools_hint(self):
        with open(self.font, "wb") as f:
            f.write(b"x")
        real = font_subset.fonttools_available
        font_subset.fonttools_available = lambda: False
        try:
            code, _, err = self.run_fs()
        finally:
            font_subset.fonttools_available = real
        self.assertEqual(code, 1)
        self.assertIn('pip install "kotoba-forge[fonts]"', err)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "charset.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.out, "KFTest.ttf")))

    def test_only_strict_batch_names_and_string_zh(self):
        h.write_json([{"id": "T1", "zh": "梨"}],
                     os.path.join(self.batches, "batch-001-ja-zh.json"))
        h.write_json([{"id": "T2", "zh": None}, "junk"],
                     os.path.join(self.batches, "batch-002-zh.json"))
        chars = font_subset.collect_chars(self.batches)
        self.assertIn("苹", chars)
        self.assertNotIn("梨", chars)


if __name__ == "__main__":
    unittest.main()
