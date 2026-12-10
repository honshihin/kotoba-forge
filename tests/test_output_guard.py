"""KF-201 regression tests: output guard and output root.

Audit scenarios R01 (backfill --out build overwrote the source
js/plugins.js), R02 (--out equal to --src rewrote the source data) and
R32 (font-subset overwrote its input font), plus game/build, `..`,
symlinks, case aliases, the --out root/legacy forms, the kotoba.toml
flow, and "zero writes on refusal".
"""
import contextlib
import io
import json
import ntpath
import os
import posixpath
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

SRC = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, SRC)

from kotoba_forge import backfill, chunk, cli, extract, flow, font_subset, paths  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEMO = os.path.join(ROOT, "demo")
with open(os.path.join(DEMO, "expected", "translations.json"),
          encoding="utf-8") as _f:
    TRANS = json.load(_f)


def snapshot(top):
    """{relative path: bytes or '<dir>' or '<link>target'} for a tree."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(top):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, top)
            if os.path.islink(full):
                snap[rel] = "<link>" + os.readlink(full)
            elif os.path.isdir(full):
                snap[rel] = "<dir>"
            else:
                with open(full, "rb") as f:
                    snap[rel] = f.read()
    return snap


def protected_snapshot(game):
    """Snapshot of the source data/, js/, img/ and audio/ trees only."""
    return {k: v for k, v in snapshot(game).items()
            if k.split(os.sep)[0] in ("data", "js", "img", "audio")}


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def can_symlink(tmp):
    try:
        os.symlink(tmp, os.path.join(tmp, ".probe-link"),
                   target_is_directory=True)
    except (OSError, NotImplementedError, AttributeError):
        return False
    os.remove(os.path.join(tmp, ".probe-link"))
    return True


def case_insensitive_fs(tmp):
    probe = os.path.join(tmp, "CaseProbe")
    os.mkdir(probe)
    try:
        return os.path.exists(os.path.join(tmp, "caseprobe"))
    finally:
        os.rmdir(probe)


def run_cli(argv):
    """Run kotoba in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="kotoba-kf201-"))
        self.game = os.path.join(self.tmp, "game")
        shutil.copytree(os.path.join(DEMO, "data"),
                        os.path.join(self.game, "data"))
        shutil.copytree(os.path.join(DEMO, "js"),
                        os.path.join(self.game, "js"))
        os.makedirs(os.path.join(self.game, "img", "pictures"))
        os.makedirs(os.path.join(self.game, "audio", "bgm"))
        with open(os.path.join(self.game, "img", "pictures", "a.png"), "wb") as f:
            f.write(b"\x89PNG")
        with open(os.path.join(self.game, "audio", "bgm", "a.ogg"), "wb") as f:
            f.write(b"OggS")
        self.data = os.path.join(self.game, "data")
        self.batches = os.path.join(self.tmp, "batches")
        entries = extract.extract_dir(
            self.data, plugins_js=os.path.join(self.game, "js", "plugins.js"))
        src = chunk.make_batches(entries, size=250)[0]
        os.makedirs(self.batches)
        with open(os.path.join(self.batches, "batch-001.json"), "w",
                  encoding="utf-8") as f:
            json.dump(src, f, ensure_ascii=False)
        with open(os.path.join(self.batches, "batch-001-zh.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{**e, "zh": TRANS[e["jp"]]} for e in src], f,
                      ensure_ascii=False)
        self.source_before = protected_snapshot(self.game)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def backfill(self, out, *extra):
        return run_cli(["backfill", "--src", self.data, "--batches",
                        self.batches, "--out", out, *extra])

    def assert_source_untouched(self):
        self.assertEqual(protected_snapshot(self.game), self.source_before,
                         "source data/js/img/audio changed")

    def assert_refused_zero_writes(self, out, *extra):
        before = snapshot(self.tmp)
        code, stdout, stderr = self.backfill(out, *extra)
        self.assertEqual(code, 4, stderr)
        self.assertIn("refusing to write", stderr)
        self.assertIn("Nothing was written", stderr)
        self.assertEqual(snapshot(self.tmp), before, "refusal wrote files")
        return stderr


# --------------------------------------------------------------- pure logic

class OutRootTest(unittest.TestCase):
    def test_data_suffix_is_legacy_data_dir(self):
        self.assertEqual(paths.resolve_out_root("build/data", posixpath),
                         ("build", "build/data", "build/js"))

    def test_other_path_is_build_root(self):
        self.assertEqual(paths.resolve_out_root("build", posixpath),
                         ("build", "build/data", "build/js"))

    def test_trailing_separator_and_dotdot(self):
        self.assertEqual(paths.resolve_out_root("build/data/", posixpath),
                         ("build", "build/data", "build/js"))
        self.assertEqual(paths.resolve_out_root("x/../build", posixpath),
                         ("build", "build/data", "build/js"))

    def test_bare_data_is_relative_to_cwd(self):
        self.assertEqual(paths.resolve_out_root("data", posixpath),
                         (".", "data", "./js"))

    def test_data_suffix_case_insensitive(self):
        self.assertEqual(paths.resolve_out_root("build/Data", posixpath),
                         ("build", "build/Data", "build/js"))

    def test_windows_forms(self):
        self.assertEqual(paths.resolve_out_root(r"C:\Games\build\data", ntpath),
                         (r"C:\Games\build", r"C:\Games\build\data",
                          r"C:\Games\build\js"))
        self.assertEqual(paths.resolve_out_root("C:/Games/build", ntpath),
                         (r"C:\Games\build", r"C:\Games\build\data",
                          r"C:\Games\build\js"))


class LexicalTest(unittest.TestCase):
    """String-level rules; ntpath cases run on every OS."""

    def test_windows_case_and_separators(self):
        self.assertTrue(paths.lexical_overlap(
            r"C:\Games\MyGame\data", "c:/games/mygame/DATA/", ntpath))

    def test_windows_dotdot(self):
        self.assertTrue(paths.lexical_overlap(
            r"C:\Games\MyGame\build\..\js", r"C:\Games\MyGame\js", ntpath))

    def test_windows_nested_both_ways(self):
        self.assertTrue(paths.lexical_overlap(
            r"C:\Games\MyGame\js\out", r"C:\Games\MyGame\js", ntpath))
        self.assertTrue(paths.lexical_overlap(
            r"C:\Games", r"C:\Games\MyGame\img", ntpath))

    def test_windows_build_under_project_root_is_fine(self):
        for prot in ("data", "js", "img", "audio"):
            self.assertFalse(paths.lexical_overlap(
                r"C:\Games\MyGame\build\data",
                "C:\\Games\\MyGame\\" + prot, ntpath))

    def test_windows_prefix_is_component_based(self):
        # "data2" is not inside "data"
        self.assertFalse(paths.lexical_overlap(
            r"C:\Games\MyGame\data2", r"C:\Games\MyGame\data", ntpath))

    def test_windows_other_drive(self):
        self.assertFalse(paths.lexical_overlap(
            r"D:\Games\MyGame\data", r"C:\Games\MyGame\data", ntpath))

    def test_windows_long_path_prefix(self):
        self.assertTrue(paths.lexical_overlap(
            r"\\?\C:\Games\MyGame\data", r"C:\Games\MyGame\data", ntpath))
        self.assertTrue(paths.lexical_overlap(
            r"\\?\UNC\server\share\game\js", r"\\server\share\game\js",
            ntpath))

    def test_windows_unc(self):
        self.assertTrue(paths.lexical_overlap(
            r"\\Server\Share\Game\Data", r"\\server\share\game\data", ntpath))
        self.assertFalse(paths.lexical_overlap(
            r"\\server\other\game\data", r"\\server\share\game\data", ntpath))

    def test_windows_protected_subtrees(self):
        got = paths.protected_subtrees(r"C:\Games\MyGame\data", ntpath)
        self.assertEqual([p for _, p in got], [
            r"C:\Games\MyGame\data", r"C:\Games\MyGame\js",
            r"C:\Games\MyGame\img", r"C:\Games\MyGame\audio"])

    def test_protected_subtrees_nonstandard_src_name(self):
        got = [p for _, p in paths.protected_subtrees("/g/data_ja", posixpath)]
        self.assertEqual(got, ["/g/data_ja", "/g/data", "/g/js", "/g/img",
                               "/g/audio"])

    def test_posix_is_case_sensitive_lexically(self):
        self.assertFalse(paths.lexical_overlap(
            "/nonexistent-kf/Game/DATA", "/nonexistent-kf/Game/data",
            posixpath))


# ----------------------------------------------------------------- backfill

class BackfillGuardTest(Base):
    def test_r01_out_build_from_project_root_keeps_source_js(self):
        """R01: run from the game root with --out build."""
        env = dict(os.environ, PYTHONPATH=os.path.abspath(SRC),
                   PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run(
            [sys.executable, "-m", "kotoba_forge", "backfill", "--src", "data",
             "--batches", self.batches, "--out", "build"],
            cwd=self.game, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assert_source_untouched()
        built = os.path.join(self.game, "build")
        actors = read_json(os.path.join(built, "data", "Actors.json"))
        self.assertEqual(actors[1]["name"], "勇者")
        js = read_text(os.path.join(built, "js", "plugins.js"))
        self.assertIn("欢迎光临！", js)
        self.assertFalse(os.path.exists(os.path.join(built, "Actors.json")))

    def test_r02_out_equal_to_src_refused(self):
        """R02: --out data from the game root."""
        env = dict(os.environ, PYTHONPATH=os.path.abspath(SRC),
                   PYTHONDONTWRITEBYTECODE="1")
        before = snapshot(self.tmp)
        r = subprocess.run(
            [sys.executable, "-m", "kotoba_forge", "backfill", "--src", "data",
             "--batches", self.batches, "--out", "data"],
            cwd=self.game, env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 4)
        self.assertIn("refusing to write", r.stderr)
        self.assertIn("source data directory", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(snapshot(self.tmp), before)

    def test_game_build_root_allowed(self):
        code, out, err = self.backfill(os.path.join(self.game, "build"))
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "data", "Map001.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "js", "plugins.js")))
        self.assert_source_untouched()

    def test_legacy_out_build_data(self):
        out = os.path.join(self.tmp, "build", "data")
        code, stdout, err = self.backfill(out)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.isfile(os.path.join(out, "Actors.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.tmp, "build", "js", "plugins.js")))
        self.assertFalse(os.path.exists(os.path.join(out, "data")))
        self.assert_source_untouched()

    def test_each_protected_subtree_refused(self):
        for name in ("data", "js", "img", "audio"):
            with self.subTest(name=name):
                err = self.assert_refused_zero_writes(
                    os.path.join(self.game, name))
                self.assertIn(f"{name}", err)

    def test_inside_protected_subtree_refused(self):
        self.assert_refused_zero_writes(os.path.join(self.game, "js", "out"))
        self.assert_refused_zero_writes(
            os.path.join(self.game, "img", "pictures", "build", "data"))

    def test_output_containing_protected_refused(self):
        # build root == game root -> data dir == source data
        self.assert_refused_zero_writes(self.game)

    def test_missing_protected_subtree_still_protected(self):
        shutil.rmtree(os.path.join(self.game, "audio"))
        self.source_before = protected_snapshot(self.game)
        self.assert_refused_zero_writes(
            os.path.join(self.game, "audio", "build"))

    def test_dotdot_alias_refused(self):
        self.assert_refused_zero_writes(
            os.path.join(self.game, "build", "..", "data"))
        self.assert_refused_zero_writes(
            os.path.join(self.game, "build", "..", "js", "x", ".."))

    def test_dotdot_that_resolves_outside_is_fine(self):
        out = os.path.join(self.game, "js", "..", "build")
        code, _, err = self.backfill(out)
        self.assertEqual(code, 0, err)
        self.assert_source_untouched()

    def test_dry_run_refused_too(self):
        self.assert_refused_zero_writes(self.data, "--dry-run")

    def test_library_api_raises_before_writing(self):
        before = snapshot(self.tmp)
        with self.assertRaises(paths.UnsafeOutputError):
            backfill.backfill_dir(self.data, self.data, {"りんご": "苹果"})
        with self.assertRaises(paths.UnsafeOutputError):
            backfill.backfill_dir(self.data, os.path.join(self.tmp, "b", "data"),
                                  {"りんご": "苹果"},
                                  js_dir=os.path.join(self.game, "js"))
        self.assertEqual(snapshot(self.tmp), before)

    def test_symlink_aliases_refused(self):
        if not can_symlink(self.tmp):
            self.skipTest("symlinks not available on this platform/account")
        alias = os.path.join(self.tmp, "alias")
        os.symlink(self.game, alias, target_is_directory=True)
        self.assert_refused_zero_writes(os.path.join(alias, "data"))
        self.assert_refused_zero_writes(alias)
        # a build root that is itself a link into js/
        link = os.path.join(self.tmp, "build-link")
        os.symlink(os.path.join(self.game, "js"), link,
                   target_is_directory=True)
        self.assert_refused_zero_writes(link)

    def test_symlinked_src_refused(self):
        if not can_symlink(self.tmp):
            self.skipTest("symlinks not available on this platform/account")
        alias = os.path.join(self.tmp, "alias")
        os.symlink(self.game, alias, target_is_directory=True)
        before = snapshot(self.tmp)
        code, _, err = run_cli(["backfill", "--src", os.path.join(alias, "data"),
                                "--batches", self.batches, "--out", self.data])
        self.assertEqual(code, 4, err)
        self.assertEqual(snapshot(self.tmp), before)

    def test_case_alias_refused_on_case_insensitive_fs(self):
        if not case_insensitive_fs(self.tmp):
            self.skipTest("file system here is case-sensitive; the Windows "
                          "case rules are covered by LexicalTest")
        self.assert_refused_zero_writes(os.path.join(self.game, "JS"))
        self.assert_refused_zero_writes(os.path.join(self.game, "Data"))

    def test_identity_check_sees_alias_lexical_check_misses(self):
        if not can_symlink(self.tmp):
            self.skipTest("symlinks not available on this platform/account")
        alias = os.path.join(self.tmp, "alias-js")
        os.symlink(os.path.join(self.game, "js"), alias,
                   target_is_directory=True)
        self.assertTrue(paths._identity_within(
            alias, os.path.join(self.game, "js")))


# --------------------------------------------------------------- font-subset

class FontGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="kotoba-kf201f-"))
        self.fonts = os.path.join(self.tmp, "fonts")
        os.makedirs(self.fonts)
        self.font = os.path.join(self.fonts, "Test.ttf")
        with open(self.font, "wb") as f:
            f.write(b"\x00\x01\x00\x00fake-font")
        self.batches = os.path.join(self.tmp, "batches")
        os.makedirs(self.batches)
        with open(os.path.join(self.batches, "batch-001-zh.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{"id": "T00001", "zh": "苹果"}], f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fs(self, out_dir, *extra, font=None):
        return run_cli(["font-subset", "--batches", self.batches,
                        "--out-dir", out_dir, "--font", font or self.font,
                        *extra])

    def assert_refused(self, *a, **k):
        before = snapshot(self.tmp)
        code, _, err = self.fs(*a, **k)
        self.assertEqual(code, 4, err)
        self.assertIn("would overwrite an input file", err)
        self.assertEqual(snapshot(self.tmp), before)

    def test_r32_out_dir_is_font_dir(self):
        """R32: --out-dir equal to the font's own directory."""
        self.assert_refused(self.fonts)

    def test_dotdot_alias(self):
        self.assert_refused(os.path.join(self.tmp, "x", "..", "fonts"))

    def test_relative_font_path(self):
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            self.assert_refused("fonts", font=os.path.join("fonts", "Test.ttf"))
        finally:
            os.chdir(cwd)

    def test_extra_chars_file_not_overwritten(self):
        extra = os.path.join(self.tmp, "keep", "charset.txt")
        os.makedirs(os.path.dirname(extra))
        with open(extra, "w", encoding="utf-8") as f:
            f.write("あ")
        self.assert_refused(os.path.join(self.tmp, "keep"),
                            "--extra-chars", extra)

    def test_symlinked_out_dir(self):
        if not can_symlink(self.tmp):
            self.skipTest("symlinks not available on this platform/account")
        link = os.path.join(self.tmp, "fonts-link")
        os.symlink(self.fonts, link, target_is_directory=True)
        self.assert_refused(link)

    def test_separate_out_dir_passes_guard(self):
        ns = types.SimpleNamespace(out_dir=os.path.join(self.tmp, "build"),
                                   font=[self.font], extra_chars=None)
        font_subset.guard(ns)  # no exception

    def test_charset_only_run_still_works(self):
        out = os.path.join(self.tmp, "build")
        code, stdout, err = run_cli(["font-subset", "--batches", self.batches,
                                     "--out-dir", out])
        self.assertEqual(code, 0, err)
        self.assertIn("苹", read_text(os.path.join(out, "charset.txt")))


# ---------------------------------------------------------------- kotoba run

class FlowGuardTest(Base):
    def write_cfg(self, **kv):
        cfg = os.path.join(self.game, "kotoba.toml")
        lines = {"src_data": "data", "batches": "work/batches",
                 "extract_out": "work/entries.json"}
        lines.update(kv)
        with open(cfg, "w", encoding="utf-8") as f:
            for k, v in lines.items():
                if isinstance(v, list):
                    f.write(f"{k} = [" + ", ".join(f'"{x}"' for x in v) + "]\n")
                else:
                    f.write(f'{k} = "{v}"\n')
        return cfg

    def flow_with_translation(self, cfg):
        args = types.SimpleNamespace(config=cfg, dry_run=False)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(flow.run_pipeline(args), 0)
        bdir = os.path.join(self.game, "work", "batches")
        src = read_json(os.path.join(bdir, "batch-001.json"))
        with open(os.path.join(bdir, "batch-001-zh.json"), "w",
                  encoding="utf-8") as f:
            json.dump([{**e, "zh": TRANS[e["jp"]]} for e in src], f,
                      ensure_ascii=False)
        with contextlib.redirect_stdout(io.StringIO()):
            return flow.run_pipeline(args)

    def source_subtrees(self):
        return protected_snapshot(self.game)

    def test_legacy_build_data_unchanged(self):
        before = self.source_subtrees()
        cfg = self.write_cfg(build_data="build/data")
        self.assertEqual(self.flow_with_translation(cfg), 0)
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "data", "Actors.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "js", "plugins.js")))
        self.assertEqual(self.source_subtrees(), before)

    def test_build_root_in_config(self):
        """build_data = "build": v0.2.0 wrote build/*.json and the SOURCE
        js/plugins.js (R01 through the config flow)."""
        before = self.source_subtrees()
        cfg = self.write_cfg(build_data="build")
        self.assertEqual(self.flow_with_translation(cfg), 0)
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "data", "Actors.json")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.game, "build", "js", "plugins.js")))
        self.assertEqual(self.source_subtrees(), before)

    def test_build_data_into_source_refused_before_any_write(self):
        cfg = self.write_cfg(build_data="data")
        before = snapshot(self.tmp)
        code, _, err = run_cli(["run", "--config", cfg])
        self.assertEqual(code, 4, err)
        self.assertIn("output data directory", err)
        self.assertEqual(snapshot(self.tmp), before,
                         "extract/chunk wrote before the refusal")

    def test_batches_into_source_refused(self):
        cfg = self.write_cfg(build_data="build/data", batches="data")
        before = snapshot(self.tmp)
        code, _, err = run_cli(["run", "--config", cfg])
        self.assertEqual(code, 4, err)
        self.assertIn("batches directory", err)
        self.assertEqual(snapshot(self.tmp), before)

    def test_font_output_over_input_refused_before_any_write(self):
        fonts = os.path.join(self.game, "fonts")
        os.makedirs(fonts)
        with open(os.path.join(fonts, "f.ttf"), "wb") as f:
            f.write(b"fake")
        cfg = self.write_cfg(build_data="build/data", fonts=["fonts/f.ttf"],
                             fonts_out="fonts")
        before = snapshot(self.tmp)
        code, _, err = run_cli(["run", "--config", cfg])
        self.assertEqual(code, 4, err)
        self.assertIn("would overwrite an input file", err)
        self.assertEqual(snapshot(self.tmp), before)


if __name__ == "__main__":
    unittest.main()
