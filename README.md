<p align="center">
  <img src="assets/banner.svg" alt="KOTOBA FORGE" width="880">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e4572e.svg" alt="License: MIT"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-252c52.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/pipeline-5%20stages-2e2a4e.svg" alt="Pipeline: 5 stages">
  <a href="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml"><img src="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center"><strong>简体中文</strong> | <a href="README.en.md">English</a> | <a href="README.ja.md">日本語</a></p>

一个纯 Python 的 RPG Maker MV/MZ 本地化工程管线：抽取全部可译文本、
切分翻译包、机械质检、安全回填、裁剪字体——不弄坏控制符、
不误翻插件标识符、不写坏 `plugins.js`。

## 为什么

汉化最常见的炸机原因不是翻得不好，而是：`\V[1]` 控制符丢了、
拿来做事件名匹配的插件参数被当成台词翻了、`plugins.js` 被当纯文本
改坏了。这条管线就是冲着这三件事设计的：

- **共用遍历**——`extract` 与 `backfill` 共用同一份遍历代码，
  抽什么就填什么，不漏不串。
- **标识符红线**——插件参数里拿来做运行时标识的（事件名、标签）
  一律保留原文，不翻。
- **结构化补丁**——`plugins.js` 的嵌套 JSON 参数按数据结构修改，
  每一行改动都过 JSON 往返校验，校验不过不动手。
- **机械质检**——条数对齐、空译、控制符多重集守恒、残留假名、
  乱码、术语漂移，连「审校报告的指令文字被误写成译文」都扫。

## 管线

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │ 翻译
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json
font-subset ──▶ charset.txt + 子集字体
```

## 快速开始

```bash
pip install -e .            # PyPI 发布筹备中
kotoba extract  --src 游戏/data路径 --out entries.json
kotoba chunk    --extract entries.json --out-dir batches        # 每包 250 条
# 翻译 batches/*.json -> batches/*-zh.json（模板见 docs/templates/）
kotoba qa       --src-dir batches --zh-dir batches --glossary glossary.md
kotoba backfill --src 游戏/data路径 --batches batches --out build/data
kotoba font-subset --batches batches --out-dir build/fonts --font 你的字体.ttf
```

嫌五条命令分开敲麻烦，可以用项目配置一键跑全程：

```bash
kotoba init                     # 生成 kotoba.toml，填上你的路径
kotoba run                      # 抽取→分包→（有译文时）质检→回填→裁字体
kotoba backfill --dry-run …     # 回填先预览：将改多少、护住多少，不落盘
```

核心管线零第三方依赖；`font-subset` 需要 `fonttools`
（`pip install kotoba-forge[fonts]`）。

## 示例工程

`demo/` 随附一个自建极简 MZ 工程——《村口的勇者》买苹果——覆盖名字框、
选择肢、插件命令、改名指令与控制符，并带参考译文；`tests/` 用它跑
全链金标准测试。

## 路线图

- v0.1——上面五环
- v0.2——MV 356、plugins.js 接线、按编号对齐回填、`kotoba.toml`＋一键 `run`、`--dry-run` 预览
- v0.3——开放插件规则库＋`inspect` 风险体检；语言对放开与 CSV / ParaTranz / .po 互通
- v0.5——可选翻译层（订阅 Agent 友好：分包递送、回收对齐、术语锁死；本体不绑任何模型）
- v1.1——图片文字本地化模块（UI 贴图）

## 许可

MIT
