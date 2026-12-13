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

A pure-Python tool for localizing RPG Maker MV/MZ projects (a command
line plus a local UI, see below): extract translatable text, split it into batches, run
mechanical QA, fill translations back safely and subset your font —
without breaking control codes, plugin identifiers or `plugins.js`, and
without touching the source project.

## Who it is for, and what it does

KOTOBA FORGE is for:

- fan-localization groups translating Japanese RPG Maker MV/MZ games;
- people translating a game themselves, by hand or with ChatGPT, Claude
  or Gemini;
- indie developers making a Chinese edition of their own Japanese MV/MZ
  game.

It does the engineering around translation: find dialogue, choices, item
names, system terms and visible plugin text; de-duplicate and split them
into batches; check for missing, misaligned or control-code-breaking
translations; write the result into a separate build directory; and,
optionally, subset a font. **It ships no model** — translations come
from people, or from a local model / API you connect yourself (see the
local UI). It also does not unpack or
decrypt games, and it does not localize text inside images. You need an
MV/MZ project you are entitled to work on, with readable `data/*.json`
and `js/plugins.js`. If you only want one-click play in Chinese, this
tool is not for you: you still supply the model or the translation,
and you still check the result.

## Why

RPG Maker games rarely break because a translation is bad. They break
because a `\V[1]` vanished, a plugin parameter that was secretly an
event-name identifier got translated, or `plugins.js` was edited as
plain text. KOTOBA FORGE is built around those failure modes:

- **One walker** — `extract` and `backfill` share one traversal,
  including `js/plugins.js` and JSON nested in plugin-command
  arguments; a test checks both sides visit the same slots.
- **Identifier protection** — known identifier keys (such as
  `TargetEventIdOrName` and `label`; add more with `--keep-keys`) keep
  their source text at any nesting depth. A plugin value that is the
  same text as dialogue, a name or another normal string also keeps its
  source text by default, and is counted. The meaning of unknown plugin
  parameters cannot be decided automatically; see Limitations.
- **Structural `plugins.js` patching** — only lines with translations
  are rewritten, every other byte is kept; the whole file is parsed
  again and may differ only in leaf strings, or it is not written.
- **Never touches the source project** — if an output would land in the
  source `data/`, `js/`, `img/` or `audio/` (or overwrite an input), the
  command refuses before writing anything, exit code 4; there is no
  override. Backfill builds and checks every file in a staging
  directory first, then replaces files one by one, restoring the
  previous build if that fails.
- **Mechanical QA** — alignment by id and source text, empty strings,
  control-code conservation (tokenised like the engine, letter case
  ignored, parameter changes reported), residual kana, encoding damage,
  glossary drift, instruction contamination, nested JSON structure.

## Pipeline

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json + build/js/plugins.js
font-subset ──▶ charset.txt + subset fonts
```

## Windows desktop build (v0.3.1)

On Windows x64, download `KOTOBA-FORGE-v0.3.1-windows-x64.zip` for
v0.3.1 from [GitHub Releases](https://github.com/honshihin/kotoba-forge/releases), unzip it into an ordinary
folder (non-ASCII names and spaces are fine) and double-click
`KOTOBA FORGE.exe`. No Python install, no administrator rights. The
source and command-line route is in Quick start below; it is not on
PyPI yet.

- The interface is shown by the system's Microsoft Edge and runs only on this computer at `127.0.0.1`; it is not a website. Without Edge it asks before falling back to the default browser.
- The package is not code-signed, so SmartScreen may stop it once: when you downloaded it from this repository only, choose "More info -> Run anyway".
- fontTools is bundled, so TTF/OTF subsetting works directly; WOFF2 needs brotli, which this package does not bundle, so WOFF2 cannot be subset yet.
- Verification scope, stated plainly: the maintainer confirmed the pre-release desktop test package on a real Windows machine for startup and window lifecycle; the full translation workflow and font subsetting have not been verified item by item on real Windows, macOS has not been verified on a real machine, and real provider keys have not been tested provider by provider.

## Quick start

```bash
git clone https://github.com/honshihin/kotoba-forge.git
cd kotoba-forge
pip install -e ".[fonts]"
kotoba extract  --src path/to/game/data --out work/entries.json
kotoba chunk    --extract work/entries.json --out-dir work/batches
kotoba qa       --src-dir work/batches --zh-dir work/batches
kotoba backfill --src path/to/game/data --batches work/batches --out build
kotoba font-subset --batches work/batches --out-dir build/fonts --font YourFont.ttf
```

1. Install from source (not on PyPI yet). Without font subsetting,
   `pip install -e .` is enough; the core has no third-party
   dependencies, `font-subset` needs `fonttools`.
2. `extract` collects the text, `chunk` splits it into
   `batch-NNN.json` files of 250 entries.
3. Give each `batch-NNN.json` to a person or an external AI and save the
   result as `batch-NNN-zh.json` (keep `id`/`kind`/`jp`, add `zh`;
   templates in `docs/templates/`), then run `qa`. Keeping `jp` is
   required: it is how misaligned translations are caught.
4. `backfill --out build` writes `build/data/`, `build/js/plugins.js`
   and `build/build-manifest.json`. An `--out` ending in `data` (such as
   `build/data`) is the data directory itself, with `plugins.js` in the
   sibling `js/`. A build directory under the game root, such as
   `game/build`, is fine.
5. `font-subset` keeps only the glyphs the translation uses and never
   overwrites the input font. How a font is wired into a game depends on
   the project and its plugins; this tool does not change font settings.
6. Test on a copy of the game first: copy `build/data/` over the copy's
   `data/`, and `build/js/plugins.js` over its `js/plugins.js` when that
   file was generated. Keep the source project untouched so you can
   compare and rebuild.

One command for the whole pipeline, from a project config:

```bash
kotoba init
kotoba run
kotoba run --dry-run
kotoba remap --old work/batches --new work/batches-new --out work/batches-remapped
```

`kotoba init` writes `kotoba.toml`; `kotoba run` extracts, chunks and —
once translations exist — runs QA, backfill and font subsetting;
`--dry-run` writes no file at all: extraction, the batch check, QA and
the backfill preview still run, font subsetting is skipped. When the game
changes, ids shift: `run` stops instead of overwriting and tells you to
carry the old translations over by source text with `kotoba remap`.

Exit codes:

| code | meaning |
|---|---|
| 0 | ok |
| 1 | problems found: QA errors, skipped translation entries, plugins.js not patched, stale batches |
| 2 | usage or config error |
| 3 | input data cannot be read or parsed |
| 4 | refused for safety; nothing was written |
| 5 | unexpected error (`--debug` shows the traceback) |

## Local UI (v0.3.0)

Since v0.3.0 there is a real local UI: `kotoba ui`. The interface
follows five steps — choose a game, extract text,
translate, check, build the Chinese edition — with a translation
workbench inside the translate and check steps. It handles one project
at a time, and the existing CLI commands remain. v0.3.1 gives it a
desktop-software layout: the five steps on the left show each step's
result directly, a three-column workbench (batches / entries / the
current entry's editor and checks), a status bar with progress and QA
results, and the model connection in a side drawer; the desktop build
uses a page heartbeat to tell the window is still open, and the local
server exits after the window closes.

```bash
kotoba ui
kotoba ui --project path/to/game
kotoba ui --port 8765 --no-browser
```

By default it picks a free port and opens a browser; `--project` opens
a game folder right away, `--port` sets the port, and `--no-browser`
only prints the address. The server binds `127.0.0.1` only, with no
option to listen on the local network; it uses the Python standard
library, so the core still has no third-party dependencies. It still
does not unpack or decrypt, and it does not localize text inside images.

The translate step can connect to your own model through one OpenAI
Chat Completions compatible client, with presets for DeepSeek, Qwen
(Alibaba Bailian), Kimi, Zhipu GLM, Doubao (Volcengine Ark), MiniMax,
Ollama, LM Studio, llama.cpp and a custom address; the address and
model name stay editable. Small chunks, resume by skipping saved lines,
cancellable; replies are matched back by id against the source batch,
missing/duplicate/malformed entries stay untranslated, and QA still
gates the build. The API key lives only in the page memory for one run
and is never stored; public endpoints must be https, http is only for
this computer or a private network. With a cloud API the game text goes
to the service you entered, at their prices, and some providers filter
content — refused lines are left untranslated, not fatal. File import
and export remain. Real provider keys have not been tested provider by
provider; for the Windows verification scope see the desktop section
above, and macOS has not been verified on a real machine.

## Limitations

- The local UI (`kotoba ui`) handles one project at a time; the command line remains.
- Mainly Japanese → Chinese: source-language detection is Japanese, batch fields are `jp`/`zh`, and the residual-kana check assumes this.
- The meaning of unknown plugin parameters cannot be decided automatically: an identifier that appears only in plugin parameters, under a key not in the known list, may still be translated. Tighten with `--keep-keys` or the patch-table `plugin_scope`, and check the counts with `--dry-run` first.
- An MV plugin command (356) argument tail is one text entry.
- Scripts (355/655, 111 conditions, 122 script operands) are not extracted; 122 can only be rewritten through patch tables.
- Non-standard `data/*.json` files (plugin data) are not extracted and are copied unchanged; `System.json` contributes only known visible text fields.
- Plugin-specific control codes are not in the built-in table; letter codes with a `[...]` parameter are still compared by name and parameter, other syntaxes are not understood.
- T ids are positional; after a game update use `kotoba remap`.
- Replacing several build files is not a transaction: if the process is killed, a mix of old and new files and a `.kotoba-backup-*` directory may remain.
- Developed on Linux (Python 3.12); CI runs Python 3.10-3.12 on Ubuntu. On Windows the maintainer has only confirmed the desktop test package's startup and window lifecycle on a real machine; the full translation workflow and font subsetting have not been verified item by item on real Windows, and macOS has not been verified on a real machine.

## Demo

`demo/` ships a tiny self-made MZ project — *The Hero at the Village
Gate* buys an apple — covering name boxes, choices, MZ/MV plugin
commands, nested `plugins.js` parameters, change name / nickname /
profile commands, `System.json` terms and control codes, plus switch
names and a BGM file name that must not be extracted. It comes with a
reference translation; `tests/` runs the full pipeline on it as a
golden test.

## Roadmap (plans, not current features)

- v0.1, v0.2 — released
- v0.3.0 — local UI + optional model interface, including the v0.2.1 safety patch
- v0.3.1 — desktop interface + Windows x64 portable package (current version)
- v0.3.x — cross-platform CI, PyPI release, output format fidelity
- v0.4 — open plugin-rule library + `inspect` risk report + offline HTML report
- v0.4.x — stable keys, language pairs, CSV / ParaTranz / PO interchange
- v0.6 — subscription-agent friendly translation layer (batch hand-off, return alignment, glossary lock; the core never binds a model)
- v1.1 — image-text localization module (UI pictures)

## License

MIT
