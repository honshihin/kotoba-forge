# Contributing / 参与贡献

Thanks for stopping by. / 感谢你点进来。

## Bug reports / 报 Bug

Open an issue with the bug template. The most useful reports include:
用 Bug 模板开 Issue，最有用的报告包含：

- your RPG Maker version (MV or MZ) and the `kotoba` command you ran
  你的 RPG Maker 版本（MV / MZ）与执行的 `kotoba` 命令
- the output of `kotoba --version` and the exit code
  `kotoba --version` 的输出与退出码
- the smallest data snippet that reproduces the problem
  能复现问题的最小数据片段
- **never upload a full commercial game's data files** — a trimmed
  snippet with the same structure is enough
  **不要上传商业游戏的完整数据文件**——结构相同的裁剪片段就够了

## Plugin patch tables / 插件补丁表

Project patch tables follow `docs/templates/patch-tables-template.json`
(`script_operands`, `plugin_scope`). Knowing which plugin parameters are
identifiers (keep source text) and which are translatable is the most
useful knowledge to share. An open per-plugin rule library is planned
for v0.4 and does not exist yet; until then, open an issue with the
plugin name, version, the parameter names and how you verified them.
Do not paste plugin source code or help text.
项目补丁表的格式见 `docs/templates/patch-tables-template.json`。哪些插件参数
是标识符（保留原文）、哪些可译，是最值得分享的知识。按插件的开放规则库
计划在 v0.4 推出，目前还没有；在此之前请开 Issue，写明插件名、版本、
参数名以及你是怎么验证的。不要贴插件源码或帮助文本。

## Code / 代码

- Pure Python, no new runtime dependencies without discussion.
  纯 Python，新增运行时依赖请先开 Issue 商量。
- Run the tests before opening a PR: `python -m unittest discover -s tests`
  (CI runs pytest on the same files). Tests must not need the network, real game data,
  system fonts or files outside the repository.
  提 PR 前先跑测试；测试不得依赖网络、真实游戏数据、系统字体或仓库外的文件。
- If extraction changes, update `demo/expected/translations.json` so it
  matches the extracted set exactly; do not loosen assertions.
  抽取结果变化时，同步更新 `demo/expected/translations.json`，不要放宽断言。
- Keep `extract` and `backfill` sharing the same walker — that symmetry
  is the project's core promise.
  `extract` 与 `backfill` 必须共用同一份遍历——这个对称性是本项目的根。
