"""KF-210: the demo covers what the docs claim, and the docs agree.

Audit R35 (demo 320 had a shape the walker never read), G-02 (README
claims), G-03 (install command), B-10 (template file names / unused
keys), I-02 (issue template).
"""
import json
import os
import re
import unittest

import _helpers as h
from kotoba_forge import qa

READMES = ("README.md", "README.en.md", "README.ja.md")


def code_blocks(path):
    return re.findall(r"```[a-z]*\n(.*?)```", h.read_text(path), re.S)


class DemoTest(unittest.TestCase):
    def setUp(self):
        self.p = h.DemoProject("kotoba-kf210-")

    def tearDown(self):
        self.p.cleanup()

    def test_reference_translation_matches_extraction_exactly(self):
        jps = [e["jp"] for e in self.p.entries()]
        self.assertEqual(len(jps), len(set(jps)))
        self.assertEqual(set(jps), set(h.TRANS))

    def test_r35_rename_commands_are_extracted(self):
        rename = {e["jp"] for e in self.p.entries()
                  if any(l.endswith(":rename") for l in e["locations"])}
        self.assertEqual(rename, {"ゆうしゃ", "店のおばあさん",
                                  "りんごを買った村口の少年。"})
        m = h.read_json(os.path.join(self.p.data, "Map001.json"))
        cmds = {c["code"]: c["parameters"]
                for c in m["events"][1]["pages"][0]["list"]}
        for code in (320, 324, 325):
            self.assertEqual(len(cmds[code]), 2)
            self.assertIsInstance(cmds[code][0], int)

    def test_full_pipeline_through_the_cli(self):
        t = self.p.tmp
        entries = os.path.join(t, "work", "entries.json")
        batches = os.path.join(t, "work", "batches")
        build = os.path.join(self.p.game, "build")
        self.assertEqual(h.run_cli(["extract", "--src", self.p.data,
                                    "--out", entries])[0], 0)
        self.assertEqual(h.run_cli(["chunk", "--extract", entries,
                                    "--out-dir", batches])[0], 0)
        src = h.read_json(os.path.join(batches, "batch-001.json"))
        h.write_json([{**e, "zh": h.TRANS[e["jp"]]} for e in src],
                     os.path.join(batches, "batch-001-zh.json"))
        code, out, _ = h.run_cli(["qa", "--src-dir", batches, "--zh-dir",
                                  batches])
        self.assertEqual(code, 0, out)
        self.assertIn("qa: 0 errors, 0 warnings", out)
        source_before = {k: v for k, v in h.snapshot(self.p.game).items()}
        code, out, err = h.run_cli(["backfill", "--src", self.p.data,
                                    "--batches", batches, "--out", build])
        self.assertEqual(code, 0, out + err)
        after = h.snapshot(self.p.game)
        for k, v in source_before.items():
            self.assertEqual(after[k], v, k)

        data = os.path.join(build, "data")
        actors = h.read_json(os.path.join(data, "Actors.json"))
        self.assertEqual(actors[1]["name"], "勇者")
        self.assertEqual(actors[1]["note"], "<hero>")
        system = h.read_json(os.path.join(data, "System.json"))
        self.assertEqual(system["terms"]["messages"]["obtainItem"], "获得了%1！")
        self.assertEqual(system["switches"][1], "りんご購入済み")
        self.assertEqual(system["titleBgm"]["name"], "村の朝")
        m = h.read_json(os.path.join(data, "Map001.json"))
        cmds = m["events"][1]["pages"][0]["list"]
        by = {}
        for c in cmds:
            by.setdefault(c["code"], []).append(c["parameters"])
        self.assertEqual(by[101][0][4], "店主")
        self.assertEqual(by[102][0][0], ["买苹果", "算了"])
        self.assertEqual(by[320][0], [1, "勇者"])
        self.assertEqual(by[324][0], [2, "店里的奶奶"])
        self.assertEqual(by[325][0], [1, "买了苹果的村口少年。"])
        self.assertEqual(by[357][0][3], {"Text": "今天天气也很好呢。",
                                         "TargetEventIdOrName": "みせぬし"})
        self.assertEqual(by[356][0], ["WeatherGreet 今天天气也很好呢。"])
        self.assertIn("\\V[1] 吃了 \\C[2]苹果\\C[0]！", json.dumps(
            h.read_json(os.path.join(data, "CommonEvents.json")),
            ensure_ascii=False).replace("\\\\", "\\"))
        lines = h.read_text(os.path.join(build, "js", "plugins.js")).splitlines()
        demo = json.loads([l for l in lines if "DemoGreeting" in l][0].rstrip(","))
        other = json.loads([l for l in lines if "OtherPlugin" in l][0].rstrip(","))
        self.assertEqual(demo["parameters"]["greeting"], "欢迎光临！")
        self.assertEqual(json.loads(demo["parameters"]["nested"]),
                         {"label": "店主"})
        self.assertEqual(demo["description"], "挨拶プラグイン")
        self.assertEqual(other["parameters"]["text"], "欢迎光临！")
        self.assertTrue(os.path.isfile(os.path.join(build, "build-manifest.json")))
        # TargetEventIdOrName; the nested label "店主" has an identity
        # translation in the demo, so it is never a replacement candidate
        self.assertIn("kept, identifier key: 1", out)


class DocsTest(unittest.TestCase):
    def path(self, *p):
        return os.path.join(h.ROOT, *p)

    def test_readme_code_blocks_identical(self):
        blocks = [code_blocks(self.path(r)) for r in READMES]
        self.assertGreaterEqual(len(blocks[0]), 3)
        self.assertEqual(blocks[0], blocks[1])
        self.assertEqual(blocks[0], blocks[2])

    def test_readme_commands_exist_in_cli(self):
        from kotoba_forge import cli
        sub = [a for a in cli.build_parser()._actions
               if a.__class__.__name__ == "_SubParsersAction"][0]
        cmds = set(sub.choices)
        for line in "\n".join(code_blocks(self.path("README.md"))).splitlines():
            if line.startswith("kotoba "):
                self.assertIn(line.split()[1], cmds, line)

    def test_readmes_state_the_same_limits(self):
        must = {
            "README.md": ["一次只处理一个项目", "日译中", "不能全自动判断",
                          "启动与窗口生命周期",
                          "macOS 尚未实机验证", "退出码"],
            "README.en.md": ["one project at a time", "Japanese → Chinese",
                             "cannot be decided automatically",
                             "startup and window lifecycle",
                             "macOS has not been verified on a real machine",
                             "Exit codes"],
            "README.ja.md": ["一度に 1 プロジェクトだけ", "日本語→中国語",
                             "自動では判断できません",
                             "起動とウィンドウのライフサイクル",
                             "macOS は実機未検証",
                             "終了コード"],
        }
        for name, phrases in must.items():
            text = h.read_text(self.path(name))
            for p in phrases:
                self.assertIn(p, text, f"{name}: {p}")
            self.assertIn('pip install -e ".[fonts]"', text)
            self.assertNotIn("pip install kotoba-forge[fonts]", text)
            # the exit-code table is the same in every language
            self.assertEqual(re.findall(r"^\| [0-5] \|.*$", text, re.M),
                             re.findall(r"^\| [0-5] \|.*$",
                                        h.read_text(self.path("README.md")),
                                        re.M))

    def test_contributing_points_to_real_files(self):
        text = h.read_text(self.path("CONTRIBUTING.md"))
        for ref in re.findall(r"`(docs/[^`]+)`", text):
            self.assertTrue(os.path.exists(self.path(ref)), ref)

    def test_patch_table_template_keys_are_used(self):
        doc = h.read_json(self.path("docs", "templates",
                                    "patch-tables-template.json"))
        src = h.read_text(self.path("src", "kotoba_forge", "backfill.py"))
        for key in doc:
            if not key.startswith("_"):
                self.assertIn(f'"{key}"', src, key)

    def test_issue_template_asks_for_version_and_redaction(self):
        text = h.read_text(self.path(".github", "ISSUE_TEMPLATE",
                                     "bug_report.md"))
        self.assertIn("kotoba --version", text)
        self.assertIn("batches/", text)
        self.assertIn("--debug", text)

    def test_translator_brief_matches_kind_field(self):
        text = h.read_text(self.path("docs", "templates",
                                     "translator-brief-template.md"))
        self.assertIn('"kind": "plugin"', text)

    def test_known_codes_documented(self):
        self.assertTrue({"V", "N", "P", "C", "I", "PX", "PY", "FS", "G"}
                        <= qa.KNOWN_CODES)


if __name__ == "__main__":
    unittest.main()
