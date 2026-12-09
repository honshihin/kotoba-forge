# KOTOBA FORGE（言の鍛冶場）

**翻，不坏。**
**Translate RPG Maker games — without breaking them.**
**壊さないための、RPGツクール翻訳工房。**

A pure-Python CLI pipeline for localizing RPG Maker MV/MZ projects:
extract every translatable string, split it into translation batches,
run mechanical QA, fill translations back — and subset your font —
without breaking control codes, plugin identifiers, or `plugins.js`.

一个纯 Python 的 RPG Maker MV/MZ 本地化工程管线：抽取全部可译文本、
切分翻译包、机械质检、安全回填、裁剪字体——不弄坏控制符、
不误翻插件标识符、不写坏 `plugins.js`。

## Why / 为什么

RPG Maker games rarely break because a translation is bad. They break
because a `\V[1]` vanished, a plugin parameter that was secretly an
event-name identifier got translated, or `plugins.js` was edited as
plain text. KOTOBA FORGE is built around those failure modes:

汉化最常见的炸机原因不是翻得不好，而是：`\V[1]` 控制符丢了、
拿来做事件名匹配的插件参数被当成台词翻了、`plugins.js` 被当纯文本
改坏了。这条管线就是冲着这三件事设计的：

- **One walker** — `extract` and `backfill` share a single traversal,
  so what is extracted is exactly what gets filled back.
  抽取与回填共用同一份遍历代码，抽什么就填什么，不漏不串。
- **Identifier redline** — plugin parameters used as runtime
  identifiers keep their source text. 插件标识符保护表，红线不翻。
- **Structural `plugins.js` patching** — with a JSON round-trip check
  on every edited line. 结构化补丁 + 逐行往返校验，校验不过不动手。
- **Mechanical QA** — id alignment, empty strings, control-code
  multiset conservation, residual kana, encoding damage, glossary
  drift, and instruction-contamination scanning.
  机械质检：条数对齐、空译、控制符多重集守恒、残留假名、乱码、
  术语漂移，连「审校报告的指令文字被误写成译文」都扫。

## Pipeline / 管线

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │ translate
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json
font-subset ──▶ charset.txt + subset fonts
```

## Quick start / 快速开始

```bash
pip install -e .            # or: pip install kotoba-forge (planned)
kotoba extract  --src path/to/data --out entries.json
kotoba chunk    --extract entries.json --out-dir batches        # 250/batch
# translate batches/*.json -> batches/*-zh.json (see docs/templates/)
kotoba qa       --src-dir batches --zh-dir batches --glossary glossary.md
kotoba backfill --src path/to/data --batches batches --out build/data
kotoba font-subset --batches batches --out-dir build/fonts --font YourFont.ttf
```

No third-party dependencies for the core pipeline; `font-subset`
needs `fonttools` (`pip install kotoba-forge[fonts]`).
核心管线零第三方依赖；font-subset 需要 fonttools。

## Demo / 示例工程

`demo/` ships a tiny self-made MZ project — *The Hero at the Village
Gate* buys an apple — covering name boxes, choices, plugin commands,
rename commands and control codes, with a reference translation.
`tests/` runs the full pipeline on it as a golden test.

`demo/` 随附一个自建极简 MZ 工程——《村口的勇者》买苹果——覆盖名字框、
选择肢、插件命令、改名指令与控制符，并带参考译文；`tests/` 用它跑
全链金标准测试。

## Roadmap / 路线

- v0.1 — the five stages above / 上面五环
- v1.1 — image-text localization module (UI pictures)
  图片文字本地化模块（UI 贴图）

## License / 许可

MIT
