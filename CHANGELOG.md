# Changelog / 更新日志

## v0.3.0 — 2026-12-10

- New local UI, `kotoba ui`. A five-step
  pipeline (choose a game, extract text, translate, check, build the
  Chinese edition) with a translation workbench inside the translate
  and check steps, one project at a time; the existing CLI commands
  remain. `--project` opens a game folder right away, `--port` sets
  the port (default: a free port) and `--no-browser` only prints the
  address. The server binds `127.0.0.1` only, with no option to listen
  on the local network, and uses the Python standard library, so the
  core still has no third-party dependencies. It does not unpack or
  decrypt, and it does not localize text inside images. Windows and
  macOS have not been verified on real machines.
- Optional model translation in the UI: the tool ships no
  model, but the translate step can connect to the user's own local
  model or API through one OpenAI Chat Completions compatible client
  (standard library only), with editable presets for DeepSeek, Qwen,
  Kimi, GLM, Doubao, MiniMax, Ollama, LM Studio, llama.cpp and custom
  endpoints. Background job with progress and cancel, small chunks,
  resume by skipping saved lines, replies matched by id against the
  source batch, QA still gates the build, file import/export remain.
  The key is kept in memory for one run only; public http is refused.
  Verified against a local mock service only, not real provider keys.
  新增本地 UI `kotoba ui`。五步流水线（选游戏 → 抽文字 → 翻译 → 检查 → 生成中文版）里嵌翻译工作台，
  一次只处理一个项目，原有 CLI 命令保留；只绑 `127.0.0.1`、标准库零依赖。
  它不解包、不解密，也不处理图片里的文字；Windows 与 macOS 尚未实机验证。
  UI 另有可选模型翻译：本体不带模型，翻译步骤可通过一个 OpenAI
  Chat Completions 兼容接口（标准库）连接用户自己的本地模型或 API，预置
  DeepSeek、通义、Kimi、GLM、豆包、MiniMax、Ollama、LM Studio、
  llama.cpp 与自定义，地址和模型名可改；后台任务可取消、断点续翻，回复按
  编号对回原文，QA 仍拦生成，文件导入导出保留；Key 只在内存，公网 http
  拒绝。只用本机 mock 服务验收，未用真实厂家 Key。

## v0.2.1 — 2026-12-10

Safety patch, first published together with v0.3.0 (it was never
released on its own). 安全补丁，随 v0.3.0 一起首次发布，未曾单独发布。 It changes what is extracted, so existing batches need
`kotoba remap` (see Migration). / 安全补丁。抽取结果有变化，旧批次需要用
`kotoba remap` 迁移。

### Never touch the source project / 不碰源工程

- Every command that writes checks its destinations first: output that
  would land in the source `data/` (and the `--src` directory itself),
  `js/`, `img/` or `audio/` — equal, inside or containing, including
  through `..`, symlinks and case-only aliases — is refused with exit
  code 4 and nothing is written. This covers `backfill` (dry-run too),
  `extract --out`, `kotoba run` (`extract_out`, `batches`, `build_data`,
  `fonts_out`), `font-subset` (never overwrites an input font or the
  `--extra-chars` file), `chunk` (never overwrites its extract file) and
  `remap`. A build directory elsewhere under the game root, such as
  `game/build`, is allowed. There is no override switch.
  所有会写文件的命令先检查目的地，落进源工程受保护子树即拒绝（退出码 4，零写入）。
- `backfill --out`: a path ending in `data` is the data directory as
  before (`--out build/data` is unchanged); any other path is a build
  root that receives `data/` and `js/`. Previously `--out build` wrote
  `build/*.json` and put `plugins.js` in `./js`, which overwrote the
  source `js/plugins.js` when run from the game root. `kotoba.toml`'s
  `build_data` follows the same rule.
- Backfill is staged: every output is written to
  `<build>/.kotoba-stage-*`, re-parsed, then moved into place file by
  file. If a move fails, installed files are removed and the previous
  ones restored. A source file that does not parse stops the run before
  the build is touched (exit 3). This is not a multi-file transaction: a
  killed process can leave a mix of files and a `.kotoba-backup-*`
  directory.
  回填先暂存、校验，再逐个替换；失败时尽力恢复旧构建。这不是多文件事务。
- New `build-manifest.json` in the build root: tool version, relative
  file names, sha256 of sources and outputs, dictionary and protection
  counts. No absolute paths, no game text.
- Files without any replacement are copied byte for byte; a source
  file's UTF-8 BOM is kept on changed files.

### Plugins / 插件

- `js/plugins.js` now goes through the shared walker used by extract
  and backfill. Identifier keys (built-in list plus `--keep-keys`) are
  honoured at any nesting depth, including JSON nested inside parameter
  strings. Plugin descriptions are editor-only and no longer extracted.
- `plugins.js` patching: only lines whose parameters change are
  rewritten (line endings and every other byte kept). A changed line
  may differ only in leaf strings, and the whole `$plugins` array is
  re-parsed and compared after patching; formatting differences such as
  extra spaces are no longer treated as failures. If the file does not
  parse as a whole, or is not in the editor's one-plugin-per-line
  layout, it is not written and the run exits 1.
- Same-text protection: a plugin value (MZ 357 argument, MV 356 tail,
  `plugins.js` parameter) that is also used as normal text keeps its
  source text; counted as `kept, same text also used outside plugins`.
- MZ 357 struct / array arguments are walked leaf by leaf instead of as
  one JSON string; MV 356 tails are `kind: "plugin"`.

### Extraction / 抽取

- Only standard MV/MZ data files are walked. Other `data/*.json` files
  are reported and copied unchanged.
- `System.json`: only `gameTitle`, `currencyUnit`, `elements`,
  `skillTypes`, `weaponTypes`, `armorTypes`, `equipTypes` and the
  strings under `terms`. Switch and variable names, asset file names and
  editor settings are no longer extracted.
- States `message3` / `message4` are extracted.
- Japanese detection also covers half-width katakana, `々`, CJK
  extension blocks and compatibility ideographs.
- UTF-8 BOM is accepted in data files, batches, patch tables, glossary
  and `kotoba.toml`.

### QA and alignment / 质检与对齐

- QA and backfill share one alignment: an entry is used only if its id
  exists AND its `jp` equals the source text. A missing or stale `jp`,
  an unknown or duplicate id, or a non-string `zh` is an error in QA and
  a skipped entry in backfill. Entry order no longer matters (info
  only).
- Findings carry codes (`QA-001` …); only `batch-NNN.json` /
  `batch-NNN-zh.json` are read.
- Control codes are tokenised like the engine: bracket-less codes
  (`\G`, `\.`, `\|`, `\!`, `\>`, `\<`, `\^`, `\$`, `\{`, `\}`, `\\`)
  are checked, letter case is ignored, parameter changes are reported,
  and an escaped backslash is not mistaken for a code.
- The katakana middle dot `・` is no longer residual kana.
- A source string that is JSON text must keep its structure.

### CLI / 命令行

- Unified exit codes: 0 ok, 1 problems found, 2 usage/config error,
  3 input data unreadable, 4 refused for safety, 5 unexpected error
  (one-line summary; `--debug` for the traceback).
- `backfill` exits 1 when entries were skipped or `plugins.js` could not
  be (fully) patched; `--allow-skips` accepts that but never bypasses
  path safety. Its summary is fixed-format lines instead of a Python
  dict.
- `kotoba run`: validates `kotoba.toml` first (exit 2 with the key
  name); stops without overwriting when existing batches no longer
  match the game (exit 1) and prints the `remap` steps; `--dry-run`
  writes no file at all; `keep_keys` may be a string or a list.
- New `kotoba remap --old --new --out`: carries translations over to
  re-chunked batches by exact source text; refuses old entries without
  `jp`; lists dropped translations in `remap-dropped.json`.
- `--version`; `extract --out` creates missing directories;
  `chunk --size` must be positive.
- `font-subset` passes the charset with `--text-file`, explains how to
  install fontTools when it is missing, and writes each font through a
  temporary file.

### Demo and docs / 示例与文档

- Demo: 320 uses the real `[actorId, name]` shape (it was never walked
  before), 324 / 325 added, `System.json` uses the real `terms`
  structure and includes switch / variable / BGM names that must not be
  extracted. `expected/translations.json` matches the extracted set
  exactly and a test keeps it that way.
- READMEs: claims rewritten to match the code; limitations listed;
  identical command blocks in all three languages.
- Issue template asks for `kotoba --version` and explains how to share
  a repro without game text; CONTRIBUTING points to the real template
  file; the unused `plugin_leaves` key was removed from the patch-table
  template.

### Migration / 迁移

Batches made with v0.2.0 still load, but extraction changed (System
locations, new fields, plugin descriptions removed, struct arguments
split), so ids shift. Run `kotoba extract` + `kotoba chunk` into a new
directory, then `kotoba remap --old OLD --new NEW --out OUT`. Old
translation entries must contain `jp`.
v0.2.0 的批次仍可读取，但抽取结果变化会导致编号移动：先抽取并分包到新目录，
再用 `kotoba remap` 迁移；旧译文条目必须带 `jp`。

## v0.2.0 — 2026-12-09

Closing the gaps between the README and the code, plus a one-command
flow. / 把门面承诺与代码对齐，再加一键全流程。

- **MV plugin commands (356)** are now walked: the command token is
  kept, the argument tail is translated.
- **plugins.js is wired end to end**: extract collects its parameter
  strings and descriptions; backfill patches it structurally
  (previously the patcher existed but was never called).
- **Dictionary alignment by id**: batch entries are matched by their
  stable id, never by position; mismatches are skipped and counted.
- **Patch tables are wired in**: `backfill --patch-tables` applies
  `script_operands` rewrites for 122 script operands and can scope
  plugins.js patching; `--keep-keys` adds identifier keys.
- **`kotoba init` / `kotoba run`**: a `kotoba.toml` project config
  drives extract -> chunk -> qa -> backfill -> font-subset in one
  command; `backfill --dry-run` previews changes and writes nothing.
- **qa** measures line width per real line (splits on actual
  newlines as well as literal `\\n` markers).
- Tests: 3 -> 11, covering every item above.

## v0.1.0 — 2026-12-09

First public release. / 首个公开发布版。

- **extract** — walk MV/MZ `data/*.json` plus `js/plugins.js`; dialogue,
  choices, scroll text, name boxes, plugin commands (MV 356 / MZ 357),
  rename commands; identical strings merged, stable `K000001` ids.
- **chunk** — split entries into translation batches (default 250/batch).
- **qa** — eight mechanical checks: id alignment, empties, control-code
  conservation, residual kana, encoding damage, glossary drift,
  over-width lines, instruction contamination.
- **backfill** — fill translations back through the same walker used by
  extract; plugin-identifier redline (event names / labels stay in the
  source language); structural `plugins.js` patching with a JSON
  round-trip check on every edited line.
- **font-subset** — build the used-character set from translations and
  subset TTF/OTF/TTC fonts with fonttools.
- Demo project *The Hero at the Village Gate* with a reference
  translation; the full pipeline runs on it as a golden test (3 tests).
- Trilingual README (Simplified Chinese primary, English, Japanese).

### Erratum (added later) / 勘误（后补）

Some items above described plans rather than code that shipped in
v0.1.0: `js/plugins.js` extraction and MV 356 were wired up in v0.2.0;
`plugins.js` patching existed but was never called until v0.2.0; ids
are `T00001`-style and positional (not stable across extractions); TTC
fonts were never tested; the 320 rename command in the demo had a shape
the walker did not read. This entry is left as published; see v0.2.0
and v0.2.1 for what changed.
以上部分条目描述的是计划而非 v0.1.0 实际交付的代码：plugins.js 抽取与 MV 356
在 v0.2.0 才接通；编号是位置式的 `T00001`，并不跨抽取稳定；TTC 未测试；Demo
中的 320 指令形状不对、从未被遍历。原条目保持发布时的样子。
