# Changelog / 更新日志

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
