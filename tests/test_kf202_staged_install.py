"""KF-202: staged build, validation, install with rollback, manifest.

Covers audit R03 (a bad data file aborted backfill half-way and left a
partial build) and failure injection into every install step.
"""
import os
import re
import unittest

import _helpers as h
from kotoba_forge import backfill, fsio


class StagedInstallTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf202-")
        self.p.write_batches()
        self.build = os.path.join(self.p.tmp, "build")
        self.out = os.path.join(self.build, "data")

    def tearDown(self):
        self.p.cleanup()

    def backfill(self, *extra):
        return h.run_cli(["backfill", "--src", self.p.data, "--batches",
                          self.p.batches, "--out", self.build, *extra])

    def first_build(self):
        code, out, err = self.backfill()
        self.assertEqual(code, 0, err)
        return h.snapshot(self.build)

    def test_r03_bad_source_file_leaves_previous_build_untouched(self):
        before = self.first_build()
        # sorts after the demo files, so v0.2.0 had already written them
        with open(os.path.join(self.p.data, "Weapons.json"), "w",
                  encoding="utf-8") as f:
            f.write('[null,{"id":1,"name":"木の剣",}]')
        code, out, err = self.backfill()
        self.assertEqual(code, 3, err)
        self.assertIn("Weapons.json", err)
        self.assertEqual(h.snapshot(self.build), before)
        self.assertEqual(h.leftovers(self.p.tmp), [])

    def test_r03_first_build_failure_writes_no_outputs(self):
        with open(os.path.join(self.p.data, "Weapons.json"), "w",
                  encoding="utf-8") as f:
            f.write("{")
        code, _, err = self.backfill()
        self.assertEqual(code, 3, err)
        self.assertFalse(os.path.exists(self.out))
        self.assertEqual(h.leftovers(self.p.tmp), [])

    def test_injected_failure_at_every_install_step_rolls_back(self):
        before = self.first_build()
        # Change the translation so the second build differs.
        trans = dict(h.TRANS, **{"ゆうしゃ": "英雄"})
        self.p.write_batches(trans=trans)
        real = fsio._replace
        calls = []

        def counting(a, b):
            calls.append((a, b))
            return real(a, b)
        fsio._replace = counting
        try:
            code, _, err = self.backfill("--dry-run")
            self.assertEqual(code, 0, err)
            self.assertEqual(calls, [], "dry-run must not move files")
        finally:
            fsio._replace = real
        n_moves = 2 * len(before) + 4  # upper bound; loop stops early
        tested = 0
        for k in range(n_moves):
            state = {"n": 0}

            def failing(a, b, k=k):
                if state["n"] == k:
                    raise OSError(28, "injected: no space left")
                state["n"] += 1
                return real(a, b)
            fsio._replace = failing
            try:
                code, _, err = self.backfill()
            finally:
                fsio._replace = real
            if code == 0:
                break  # k is past the last move
            tested += 1
            with self.subTest(fail_at_move=k):
                self.assertEqual(code, 5, err)
                self.assertIn("previous build was restored", err)
                self.assertEqual(h.snapshot(self.build), before)
                self.assertEqual(h.leftovers(self.p.tmp), [])
        self.assertGreater(tested, 10)
        # and the build finally succeeds with the new translation
        actors = h.read_json(os.path.join(self.out, "Actors.json"))
        self.assertEqual(actors[1]["name"], "英雄")

    def test_injected_failure_without_previous_build(self):
        real = fsio._replace
        state = {"n": 0}

        def failing(a, b):
            if state["n"] == 3:
                raise OSError(13, "injected: permission denied")
            state["n"] += 1
            return real(a, b)
        fsio._replace = failing
        try:
            code, _, err = self.backfill()
        finally:
            fsio._replace = real
        self.assertEqual(code, 5, err)
        files = [k for k, v in h.snapshot(self.build).items() if v != "<dir>"] \
            if os.path.exists(self.build) else []
        self.assertEqual(files, [], "installed files must be removed again")
        self.assertEqual(h.leftovers(self.p.tmp), [])

    def test_validation_failure_installs_nothing(self):
        before = self.first_build()
        real = backfill._validate

        def bad(stage):
            raise RuntimeError("injected validation failure")
        backfill._validate = bad
        try:
            code, _, err = self.backfill()
        finally:
            backfill._validate = real
        self.assertEqual(code, 5)
        self.assertEqual(h.snapshot(self.build), before)
        self.assertEqual(h.leftovers(self.p.tmp), [])

    def test_dry_run_creates_nothing(self):
        before = h.snapshot(self.p.tmp)
        code, out, err = self.backfill("--dry-run")
        self.assertEqual(code, 0, err)
        self.assertEqual(h.snapshot(self.p.tmp), before)

    def test_unchanged_files_are_byte_copies(self):
        self.p.write_batches(trans={})  # nothing translated
        code, _, err = self.backfill()
        self.assertEqual(code, 0, err)
        for name in os.listdir(self.p.data):
            self.assertEqual(h.read_bytes(os.path.join(self.out, name)),
                             h.read_bytes(os.path.join(self.p.data, name)),
                             name)

    def test_files_not_produced_by_the_build_are_left_alone(self):
        self.first_build()
        extra = os.path.join(self.out, "Extra.txt")
        with open(extra, "w", encoding="utf-8") as f:
            f.write("mine")
        code, _, err = self.backfill()
        self.assertEqual(code, 0, err)
        self.assertEqual(h.read_text(extra), "mine")

    def test_manifest(self):
        self.first_build()
        path = os.path.join(self.build, "build-manifest.json")
        doc = h.read_json(path)
        text = h.read_text(path)
        self.assertEqual(doc["schema"], "kotoba-forge/build-manifest")
        self.assertEqual(doc["schema_version"], 1)
        import hashlib
        for src in doc["source"]:
            real = os.path.join(self.p.game, *src["file"].split("/"))
            self.assertEqual(src["sha256"],
                             hashlib.sha256(h.read_bytes(real)).hexdigest())
        for out in doc["outputs"]:
            real = os.path.join(self.build, *out["file"].split("/"))
            self.assertEqual(out["sha256"],
                             hashlib.sha256(h.read_bytes(real)).hexdigest())
        self.assertNotIn(self.p.tmp, text)
        self.assertNotIn(os.path.expanduser("~"), text)
        self.assertIsNone(re.search(r"[A-Za-z]:\\\\|\"/", text),
                          "absolute path in manifest")
        self.assertIsNone(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", text),
                          "game text in manifest")
        self.assertGreater(doc["dictionary"]["aligned"], 0)
        self.assertGreater(doc["stats"]["replaced"], 0)


if __name__ == "__main__":
    unittest.main()
