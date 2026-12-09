<p align="center">
  <img src="assets/banner.svg" alt="KOTOBA FORGE" width="880">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e4572e.svg" alt="License: MIT"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-252c52.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/pipeline-5%20stages-2e2a4e.svg" alt="Pipeline: 5 stages">
  <a href="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml"><img src="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center"><a href="README.md">简体中文</a> | <strong>English</strong> | <a href="README.ja.md">日本語</a></p>

A pure-Python CLI pipeline for localizing RPG Maker MV/MZ projects:
extract every translatable string, split it into translation batches,
run mechanical QA, fill translations back — and subset your font —
without breaking control codes, plugin identifiers, or `plugins.js`.

## Why

RPG Maker games rarely break because a translation is bad. They break
because a `\V[1]` vanished, a plugin parameter that was secretly an
event-name identifier got translated, or `plugins.js` was edited as
plain text. KOTOBA FORGE is built around those failure modes:

- **One walker** — `extract` and `backfill` share a single traversal,
  so what is extracted is exactly what gets filled back.
- **Identifier redline** — plugin parameters used as runtime
  identifiers (event names, labels) keep their source text.
- **Structural `plugins.js` patching** — nested JSON parameters are
  patched as data, with a JSON round-trip check on every edited line.
- **Mechanical QA** — id alignment, empty strings, control-code
  multiset conservation, residual kana, encoding damage, glossary
  drift, and instruction-contamination scanning.

## Pipeline

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │ translate
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json
font-subset ──▶ charset.txt + subset fonts
```

## Quick start

```bash
pip install -e .            # PyPI release planned
kotoba extract  --src path/to/data --out entries.json
kotoba chunk    --extract entries.json --out-dir batches        # 250/batch
# translate batches/*.json -> batches/*-zh.json (see docs/templates/)
kotoba qa       --src-dir batches --zh-dir batches --glossary glossary.md
kotoba backfill --src path/to/data --batches batches --out build/data
kotoba font-subset --batches batches --out-dir build/fonts --font YourFont.ttf
```

No third-party dependencies for the core pipeline; `font-subset`
needs `fonttools` (`pip install kotoba-forge[fonts]`).

## Demo

`demo/` ships a tiny self-made MZ project — *The Hero at the Village
Gate* buys an apple — covering name boxes, choices, plugin commands,
rename commands and control codes, with a reference translation.
`tests/` runs the full pipeline on it as a golden test.

## Roadmap

- v0.1 — the five stages above
- v0.2 — MV 356, plugins.js wiring, id-aligned backfill, `kotoba.toml` + one-command `run`, `--dry-run`
- v0.3 — open plugin-rule library + `inspect`; language pairs & CSV / ParaTranz / PO interchange
- v0.5 — optional translation layer (subscription-agent friendly: batch hand-off, return alignment, glossary lock; the core never binds a model)
- v1.1 — image-text localization module (UI pictures)

## License

MIT
