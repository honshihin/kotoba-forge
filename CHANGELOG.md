# Changelog / 更新日志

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

## Unreleased / 未发布

- CI: GitHub Actions runs the golden tests on Python 3.10–3.12.
