"""KF-207: `kotoba run` re-run safety, config validation, exit codes.

Audit R26 (run --dry-run wrote files; a stale batch-002 survived),
R27 (missing build_data -> traceback), R29 (backfill exit 0 with skips
and plugins.js failures), R30 (no --version), F-06 (extract --out into
a missing directory, tracebacks).
"""
import contextlib
import io
import os
import unittest

import _helpers as h
from kotoba_forge import __version__, cli, extract

try:
    import tomllib  # noqa: F401
    HAVE_TOMLLIB = True
except ModuleNotFoundError:
    HAVE_TOMLLIB = False


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf207-")
        self.cfg = os.path.join(self.p.game, "kotoba.toml")
        self.write_cfg()

    def tearDown(self):
        self.p.cleanup()

    def write_cfg(self, text=None, **kv):
        lines = {"src_data": '"data"', "batches": '"work/batches"',
                 "build_data": '"build/data"',
                 "extract_out": '"work/entries.json"'}
        lines.update(kv)
        if text is None:
            text = "".join(f"{k} = {v}\n" for k, v in lines.items()
                           if v is not None)
        with open(self.cfg, "w", encoding="utf-8") as f:
            f.write(text)

    def run_flow(self, *extra):
        return h.run_cli(["run", "--config", self.cfg, *extra])

    @property
    def bdir(self):
        return os.path.join(self.p.game, "work", "batches")

    def translate(self):
        src = h.read_json(os.path.join(self.bdir, "batch-001.json"))
        h.write_json([{**e, "zh": h.TRANS[e["jp"]]} for e in src],
                     os.path.join(self.bdir, "batch-001-zh.json"))

    def test_end_to_end_and_rerun(self):
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)
        self.assertIn("batches: 1 written", out)
        self.translate()
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)
        self.assertIn("match the existing batches", out)
        self.assertIn("  replaced: ", out)
        actors = h.read_json(os.path.join(self.p.game, "build", "data",
                                          "Actors.json"))
        self.assertEqual(actors[1]["name"], "勇者")
        # third run: nothing changes, still fine
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)

    def test_r26_dry_run_writes_nothing(self):
        before = h.snapshot(self.p.tmp)
        code, out, err = self.run_flow("--dry-run")
        self.assertEqual(code, 0, out + err)
        self.assertIn("would be written (dry-run)", out)
        self.assertEqual(h.snapshot(self.p.tmp), before)
        # and with translations present (qa + backfill preview)
        self.assertEqual(self.run_flow()[0], 0)
        self.translate()
        before = h.snapshot(self.p.tmp)
        code, out, err = self.run_flow("--dry-run")
        self.assertEqual(code, 0, out + err)
        self.assertIn("dry-run: nothing written", out)
        self.assertEqual(h.snapshot(self.p.tmp), before)

    def test_r26_stale_batches_stop_the_run(self):
        self.assertEqual(self.run_flow()[0], 0)
        self.translate()
        items = os.path.join(self.p.data, "Items.json")
        data = h.read_json(items)
        data.append({"id": 3, "name": "銅の盾", "description": "", "note": ""})
        h.write_json(data, items)
        before = h.snapshot(os.path.join(self.p.game, "work"))
        code, out, err = self.run_flow()
        self.assertEqual(code, 1, out + err)
        self.assertIn("no longer match the game data", out)
        self.assertIn("kotoba remap --old work/batches", out)
        self.assertEqual(h.snapshot(os.path.join(self.p.game, "work")), before)
        self.assertFalse(os.path.exists(os.path.join(self.p.game, "build")))

    def test_r26_extra_old_batch_file_stops_the_run(self):
        self.assertEqual(self.run_flow()[0], 0)
        stale = os.path.join(self.bdir, "batch-002.json")
        h.write_json([{"id": "T99999", "kind": "text", "jp": "古い",
                       "refs": 1, "first_ref": "x"}], stale)
        code, out, _ = self.run_flow()
        self.assertEqual(code, 1)
        self.assertTrue(os.path.exists(stale))

    def test_metadata_only_change_is_accepted(self):
        self.assertEqual(self.run_flow()[0], 0)
        self.translate()
        # a second use of an existing line changes "refs" only
        m = os.path.join(self.p.data, "Map001.json")
        data = h.read_json(m)
        data["events"].append({"id": 2, "name": "村人", "pages": [{"list": [
            {"code": 401, "indent": 0, "parameters": ["また来てね。"]},
            {"code": 0, "indent": 0, "parameters": []}]}]})
        h.write_json(data, m)
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)
        batch = h.read_json(os.path.join(self.bdir, "batch-001.json"))
        refs = {e["jp"]: e["refs"] for e in batch}
        self.assertEqual(refs["また来てね。"], 2)

    def test_r27_config_errors_exit_2(self):
        cases = {
            "missing build_data": dict(build_data=None),
            "wrong type": dict(batch_size='"many"'),
            "non-positive batch_size": dict(batch_size="0"),
            "src_data missing": dict(src_data='"nope/data"'),
            "glossary missing": dict(glossary='"nope.md"'),
            "font missing": dict(fonts='["nope.ttf"]'),
        }
        for name, kv in cases.items():
            with self.subTest(name):
                self.write_cfg(**kv)
                before = h.snapshot(self.p.tmp)
                code, out, err = self.run_flow()
                self.assertEqual(code, 2, out + err)
                self.assertIn("config error in kotoba.toml", err)
                self.assertNotIn("Traceback", err)
                self.assertEqual(h.snapshot(self.p.tmp), before)

    @unittest.skipUnless(HAVE_TOMLLIB, "Python 3.10 uses the lenient "
                         "fallback parser, which accepts this input (R28, "
                         "planned for v0.3.x / KF-223)")
    def test_toml_syntax_error(self):
        self.write_cfg(text='src_data = "data\n')
        code, _, err = self.run_flow()
        self.assertEqual(code, 2)
        self.assertIn("cannot parse", err)

    def test_fallback_parser_error_is_a_config_error(self):
        self.write_cfg(text='src_data = "data"\nbatches = "b"\n'
                            'build_data = "build/data"\nstrict = true\n')
        import sys
        saved = sys.modules.get("tomllib")
        sys.modules["tomllib"] = None  # force the Python 3.10 code path
        try:
            code, _, err = self.run_flow()
        finally:
            if saved is None:
                sys.modules.pop("tomllib", None)
            else:
                sys.modules["tomllib"] = saved
        self.assertEqual(code, 2, err)
        self.assertIn("cannot parse", err)
        self.assertNotIn("Traceback", err)

    def test_missing_config_file(self):
        code, _, err = h.run_cli(["run", "--config",
                                  os.path.join(self.p.tmp, "none.toml")])
        self.assertEqual(code, 2)
        self.assertIn("kotoba init", err)

    def test_keep_keys_as_list_and_unknown_key_warning(self):
        self.write_cfg(keep_keys='["greeting"]', colour='"blue"')
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)
        self.assertIn("unknown key 'colour'", err)
        self.translate()
        code, out, err = self.run_flow()
        self.assertEqual(code, 0, out + err)
        js = h.read_text(os.path.join(self.p.game, "build", "js", "plugins.js"))
        self.assertIn('"greeting":"いらっしゃい！"', js)


class BackfillExitTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf207b-")
        self.out = os.path.join(self.p.tmp, "build")

    def tearDown(self):
        self.p.cleanup()

    def backfill(self, *extra):
        return h.run_cli(["backfill", "--src", self.p.data, "--batches",
                          self.p.batches, "--out", self.out, *extra])

    def test_clean_run_exit_0_and_fixed_format(self):
        self.p.write_batches()
        code, out, err = self.backfill()
        self.assertEqual(code, 0, out + err)
        for prefix in ("dictionary: ", "replaced: ", "kept, identifier key: ",
                       "kept, same text also used outside plugins: ",
                       "script operands rewritten: ", "plugins.js patched: ",
                       "written: "):
            self.assertIn("\n" + prefix, "\n" + out)
        self.assertNotIn("{'", out)  # no raw dict repr any more

    def test_r29_skipped_entries_exit_1_unless_allowed(self):
        self.p.write_batches(mutate=lambda zh: zh + [
            {"id": "T77777", "jp": "?", "zh": "?"}])
        code, out, _ = self.backfill()
        self.assertEqual(code, 1)
        self.assertIn("problem: 1 translation entries were skipped", out)
        self.assertTrue(os.path.exists(os.path.join(self.out, "data")))
        code, out, _ = self.backfill("--allow-skips")
        self.assertEqual(code, 0)

    def test_r29_plugins_js_problem_exit_1(self):
        js = h.read_text(self.p.plugins_js).replace(
            '{"name":"OtherPlugin"', '{"name":"OtherPlugin",,')
        with open(self.p.plugins_js, "w", encoding="utf-8") as f:
            f.write(js)
        self.p.write_batches()
        code, out, _ = self.backfill()
        self.assertEqual(code, 1)
        self.assertIn("could not be parsed: OtherPlugin", out)

    def test_allow_skips_does_not_bypass_path_safety(self):
        self.p.write_batches()
        code, _, err = h.run_cli(["backfill", "--src", self.p.data, "--batches",
                                  self.p.batches, "--out", self.p.data,
                                  "--allow-skips"])
        self.assertEqual(code, 4)


class CliTest(unittest.TestCase):
    def test_r30_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            cli.main(["--version"])
        self.assertEqual(cm.exception.code, 0)
        self.assertIn(__version__, out.getvalue())

    def test_usage_error_exit_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            cli.main(["chunk", "--extract", "x", "--out-dir", "y", "--size", "0"])
        self.assertEqual(cm.exception.code, 2)

    def test_unexpected_error_summary_exit_5_and_debug(self):
        real = extract.extract_dir

        def boom(*a, **k):
            raise ZeroDivisionError("injected")
        extract.extract_dir = boom
        p = h.DemoProject("kotoba-kf207c-")
        try:
            argv = ["extract", "--src", p.data, "--out",
                    os.path.join(p.tmp, "e.json")]
            code, _, err = h.run_cli(argv)
            self.assertEqual(code, 5)
            self.assertIn("unexpected error: ZeroDivisionError: injected", err)
            self.assertIn("--debug", err)
            self.assertNotIn("Traceback", err)
            with self.assertRaises(ZeroDivisionError):
                h.quiet(cli.main, argv + ["--debug"])
        finally:
            extract.extract_dir = real
            p.cleanup()

    def test_extract_out_creates_directory(self):
        p = h.DemoProject("kotoba-kf207d-")
        try:
            out = os.path.join(p.tmp, "work", "deep", "entries.json")
            code, _, err = h.run_cli(["extract", "--src", p.data, "--out", out])
            self.assertEqual(code, 0, err)
            self.assertTrue(os.path.isfile(out))
        finally:
            p.cleanup()

    def test_bad_source_json_exit_3(self):
        p = h.DemoProject("kotoba-kf207e-")
        try:
            with open(os.path.join(p.data, "Items.json"), "w",
                      encoding="utf-8") as f:
                f.write("[")
            code, _, err = h.run_cli(["extract", "--src", p.data, "--out",
                                      os.path.join(p.tmp, "e.json")])
            self.assertEqual(code, 3)
            self.assertIn("cannot parse data/Items.json", err)
        finally:
            p.cleanup()


if __name__ == "__main__":
    unittest.main()
