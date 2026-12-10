---
name: Bug report / 报告问题
about: Something broke, or the pipeline broke a game / 出了问题，或管线把游戏弄坏了
labels: bug
---

**Version / 版本**: output of `kotoba --version`

**Command and exit code / 命令与退出码**: the `kotoba` command you ran and its exit code (0–5)
（执行的 `kotoba` 命令与退出码）

**Stage / 出问题的环节**: extract | chunk | qa | backfill | remap | run | font-subset

**What happened / 发生了什么**:

**Expected / 期望结果**:

**Minimal repro / 最小复现**: a tiny self-made data/*.json sample with the same structure
（自建的极简 data/*.json 样本，结构相同即可）

Before posting, please / 提交前请：

- **Never attach a commercial game's data, text, `batches/`, `entries.json`
  or a full `plugins.js`.** Batches and entries contain the whole game
  text. Cut the problem down to one event or one plugin line and replace
  the text with your own words.
  **不要附商业游戏的数据或原文，也不要附 `batches/`、`entries.json` 或完整的
  `plugins.js`**——批次与 entries 含整部游戏文本。把问题裁到一个事件或一行
  插件配置，并把文本换成你自己写的。
- Plugin names are fine; do not paste plugin source code or help text.
  插件名可以写；不要贴插件源码或帮助文本。
- Output from `--debug` contains local paths such as your user name;
  replace them (e.g. with `<home>`).
  `--debug` 的输出含本机路径（例如用户名），请替换掉。
- `build-manifest.json` contains only relative names, hashes and counts
  and is safe to attach.
  `build-manifest.json` 只含相对文件名、哈希与计数，可以附上。

**Environment / 环境**: OS, Python version, MV or MZ
