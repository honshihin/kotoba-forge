<p align="center">
  <img src="assets/banner.svg" alt="KOTOBA FORGE" width="880">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-e4572e.svg" alt="License: MIT"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-252c52.svg" alt="Python 3.10+"></a>
  <img src="https://img.shields.io/badge/pipeline-5%20stages-2e2a4e.svg" alt="Pipeline: 5 stages">
  <a href="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml"><img src="https://github.com/honshihin/kotoba-forge/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

<p align="center"><a href="README.md">简体中文</a> | <a href="README.en.md">English</a> | <strong>日本語</strong></p>

RPG Maker MV/MZ プロジェクトのローカライズのための、純 Python 製
CLI パイプラインです。翻訳可能な文字列をすべて抽出し、翻訳バッチに
分割し、機械的 QA をかけ、安全に埋め戻し、フォントをサブセット化
します——制御文字、プラグイン識別子、`plugins.js` を壊すことなく。

## なぜ作ったか

RPGツクール作品が壊れる原因は、たいてい翻訳の質ではありません。
`\V[1]` が消えた、イベント名マッチング用のプラグインパラメータを
台詞と間違えて訳してしまった、`plugins.js` をプレーンテキストとして
編集して壊した——この3つです。本パイプラインはこの故障モードの
ために設計されています：

- **単一の走査コード**——`extract` と `backfill` が同じ走査を共有し、
  抽出したものがそのまま埋め戻されます。
- **識別子のレッドライン**——実行時識別子として使われるプラグイン
  パラメータ（イベント名、ラベル）は原文のまま保持します。
- **構造的パッチ**——`plugins.js` のネストした JSON パラメータを
  データとして書き換え、編集した全行に JSON ラウンドトリップ
  チェックをかけます。
- **機械的 QA**——ID の整合、空訳、制御コードの多重集合の保存、
  残留かな、文字化け、用語集とのドリフト、そして校閲指示文の
  誤混入スキャンまで行います。

## パイプライン

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │ 翻訳
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json
font-subset ──▶ charset.txt + サブセット化フォント
```

## クイックスタート

```bash
pip install -e .            # PyPI リリース準備中
kotoba extract  --src path/to/data --out entries.json
kotoba chunk    --extract entries.json --out-dir batches        # 250件/バッチ
# batches/*.json を翻訳 -> batches/*-zh.json（docs/templates/ 参照）
kotoba qa       --src-dir batches --zh-dir batches --glossary glossary.md
kotoba backfill --src path/to/data --batches batches --out build/data
kotoba font-subset --batches batches --out-dir build/fonts --font YourFont.ttf
```

コアパイプラインにサードパーティ依存はありません。`font-subset`
には `fonttools` が必要です（`pip install kotoba-forge[fonts]`）。

## デモ

`demo/` には自作の極小 MZ プロジェクト——『村口の勇者』がリンゴを
買うだけの話——が付属します。名前ボックス、選択肢、プラグイン
コマンド、名前変更コマンド、制御文字をカバーし、参照訳も付いて
います。`tests/` がこれを使ってパイプライン全体のゴールデン
テストを実行します。

## ロードマップ

- v0.1——上記5ステージ
- v0.2——MV 356、plugins.js 連携、ID 照合バックフィル、`kotoba.toml`＋一括 `run`、`--dry-run`
- v0.3——プラグインルールライブラリ＋`inspect`、言語ペアと CSV / ParaTranz / PO 互換
- v0.5——任意の翻訳レイヤー（サブスク型 Agent 向け：バッチ受け渡し、回収照合、用語ロック；本体はモデルに依存しない）
- v1.1——画像内テキストのローカライズモジュール（UI 画像）

## ライセンス

MIT
