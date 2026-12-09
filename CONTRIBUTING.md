# Contributing / 参与贡献

Thanks for stopping by. / 感谢你点进来。

## Bug reports / 报 Bug

Open an issue with the bug template. The most useful reports include:
用 Bug 模板开 Issue，最有用的报告包含：

- your RPG Maker version (MV or MZ) and the `kotoba` command you ran
  你的 RPG Maker 版本（MV / MZ）与执行的 `kotoba` 命令
- the smallest data snippet that reproduces the problem
  能复现问题的最小数据片段
- **never upload a full commercial game's data files** — a trimmed
  snippet with the same structure is enough
  **不要上传商业游戏的完整数据文件**——结构相同的裁剪片段就够了

## Plugin patch tables / 插件补丁表

The most welcome contributions are new entries for
`docs/templates/patch2-tables.template.json`: per-plugin rules for
which parameters are identifiers (keep source text) and which are
translatable. One plugin per PR, with a note on how you verified it.
最欢迎的贡献是给补丁表模板添新插件的规则：哪些参数是标识符
（保留原文）、哪些可译。一个插件一个 PR，并注明你是怎么验证的。

## Code / 代码

- Pure Python, no new runtime dependencies without discussion.
  纯 Python，新增运行时依赖请先开 Issue 商量。
- Run the golden tests before opening a PR: `python -m pytest tests/ -q`
  提 PR 前先跑金标准测试。
- Keep `extract` and `backfill` sharing the same walker — that symmetry
  is the project's core promise.
  `extract` 与 `backfill` 必须共用同一份遍历——这个对称性是本项目的根。
