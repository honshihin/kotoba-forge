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
ツールです（コマンドラインとローカル UI。下記参照）。翻訳可能な文字列を抽出し、翻訳バッチに分割し、
機械的 QA をかけ、安全に埋め戻し、フォントをサブセット化します——
制御文字、プラグイン識別子、`plugins.js` を壊さず、元プロジェクトにも
触れずに。

## 誰のための道具か、何をするのか

KOTOBA FORGE は次の人たちのための道具です：

- 日本語の RPG Maker MV/MZ 作品を中国語化する有志ローカライズチーム；
- 手作業、または ChatGPT・Claude・Gemini を使って自分で訳したい人；
- 自分の日本語 MV/MZ 作品の中国語版を作りたいインディー開発者。

担当するのは翻訳の前後のエンジニアリングです。台詞、選択肢、アイテム名、
システム用語、プラグイン内の表示テキストを探し、重複を除いてバッチに分け、
訳し漏れ・ずれ・制御文字の破壊を検査し、別のビルドディレクトリへ書き出し、
必要ならフォントをサブセット化します。**モデルは同梱しません**。訳文は人、または自分で接続する
ローカルモデル／API が用意します（ローカル UI 参照）。ゲームの展開・復号や、画像内テキストのローカライズも
行いません。扱う権利があり、`data/*.json` と `js/plugins.js` を直接読める
MV/MZ プロジェクトが必要です。ワンクリックで中国語版を遊びたいだけなら、
このツールは向いていません。モデルや訳文は自分で用意し、結果の確認も必要です。

## なぜ作ったか

RPGツクール作品が壊れる原因は、たいてい翻訳の質ではありません。
`\V[1]` が消えた、イベント名マッチング用のプラグインパラメータを
台詞と間違えて訳してしまった、`plugins.js` をプレーンテキストとして
編集して壊した——本パイプラインはこうした故障モードのために
設計されています：

- **単一の走査コード**——`extract` と `backfill` が同じ走査を共有します。
  `js/plugins.js` とプラグインコマンド引数内のネストした JSON も含み、
  両者が同じスロットを通ることをテストで確認しています。
- **識別子の保護**——既知の識別子キー（`TargetEventIdOrName`、`label` など。
  `--keep-keys` で追加可能）はネストの深さを問わず原文のまま保持します。
  台詞や名前など通常テキストと同じ文字列のプラグイン値も、既定で原文を
  保持して件数を数えます。未知のプラグインのパラメータの意味は自動では
  判断できません（「制限」参照）。
- **構造的パッチ**——`plugins.js` は訳文のある行だけを書き直し、他の
  バイトはそのままです。書き換え後はファイル全体を再解析し、構造上は
  葉の文字列以外の変化を許しません。満たさなければ書き出しません。
- **元プロジェクトに触れない**——出力が元プロジェクトの `data/`・`js/`・
  `img/`・`audio/` に入る場合（または入力を上書きする場合）、書き込む前に
  拒否し、終了コード 4 で終わります。回避オプションはありません。
  バックフィルはまずステージングディレクトリで全ファイルを生成・検証し、
  その後 1 ファイルずつ置き換え、失敗時は旧ビルドの復元を試みます。
- **機械的 QA**——ID と原文による照合、空訳、制御文字の保存（エンジンと
  同じ規則で分割し、英字の大小は区別せず、パラメータの変化は報告）、
  残留かな、文字化け、用語集とのドリフト、指示文の誤混入、ネストした
  JSON の構造。

## パイプライン

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json + build/js/plugins.js
font-subset ──▶ charset.txt + subset fonts
```

## Windows デスクトップ版（v0.3.1）

Windows x64 では [GitHub Releases](https://github.com/honshihin/kotoba-forge/releases) から v0.3.1 の
`KOTOBA-FORGE-v0.3.1-windows-x64.zip` をダウンロードし、通常の
フォルダ（日本語名・空白入りでも可）に展開して `KOTOBA FORGE.exe` を
ダブルクリックするだけで使えます。Python のインストールも管理者権限も
不要です。ソースとコマンドラインの使い方は下のクイックスタートを
参照してください。PyPI には未公開です。

- 画面はシステム付属の Microsoft Edge で表示され、このコンピューターの `127.0.0.1` だけで動きます。ウェブサイトではありません。Edge がない場合は、既定のブラウザに切り替えるか確認します。
- パッケージにコード署名はないため、SmartScreen に一度止められることがあります。このリポジトリからだけダウンロードした場合に「詳細情報 → 実行」を選んでください。
- fontTools を同梱しているので TTF/OTF はそのままサブセット化できます。WOFF2 には brotli が必要ですが本パッケージには同梱していないため、まだサブセット化できません。
- 検証範囲を明記します：リリース前のデスクトップテストパッケージは、メンテナーが Windows 実機で起動とウィンドウのライフサイクルに問題がないことを確認しました。Windows 上の翻訳ワークフロー全体とフォントのサブセット化は実機で項目ごとに検証しておらず、macOS は実機未検証で、実在する事業者の Key も事業者ごとに検証していません。

## クイックスタート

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

1. ソースからインストールします（PyPI には未公開）。フォントの
   サブセット化が不要なら `pip install -e .` で十分です。コアには
   サードパーティ依存がなく、`font-subset` には `fonttools` が必要です。
2. `extract` で文字列を抽出し、`chunk` で 250 件ずつの `batch-NNN.json`
   に分割します。
3. 各 `batch-NNN.json` を人または外部 AI に渡し、結果を
   `batch-NNN-zh.json` として保存します（`id`/`kind`/`jp` を残して `zh` を
   追加。テンプレートは `docs/templates/`）。その後 `qa` を実行します。
   `jp` は必須です。訳文のずれを検出する基準になります。
4. `backfill --out build` は `build/data/`、`build/js/plugins.js`、
   `build/build-manifest.json` を書き出します。`--out` が `data` で終わる
   場合（`build/data` など）はそれ自体がデータディレクトリで、
   `plugins.js` は隣の `js/` に書き出されます。`game/build` のように
   プロジェクトルート配下のビルドディレクトリは使えます。
5. `font-subset` は訳文で使う字形だけを残し、入力フォントを上書きしません。
   フォントをゲームへどう組み込むかはプロジェクトとプラグイン次第であり、
   本ツールはフォント設定を変更しません。
6. まずゲームのコピーで試します。`build/data/` をコピーの `data/` へ、
   生成されていれば `build/js/plugins.js` を `js/plugins.js` へ上書きします。
   元プロジェクトは触らずに残し、比較と再ビルドができるようにします。

プロジェクト設定から全工程を一括実行できます：

```bash
kotoba init
kotoba run
kotoba run --dry-run
kotoba remap --old work/batches --new work/batches-new --out work/batches-remapped
```

`kotoba init` で `kotoba.toml` を生成し、`kotoba run` で抽出・分割・
（訳文があれば）QA・バックフィル・フォントのサブセット化を順に行います。
`--dry-run` はファイルを一切書きません。抽出・バッチ確認・QA・
バックフィルのプレビューは実行し、フォントのサブセット化は省略します。ゲームが
更新されると ID がずれるため、`run` は上書きせずに停止し、
`kotoba remap` で旧訳文を原文基準で新しいバッチに移すよう案内します。

終了コード：

| code | meaning |
|---|---|
| 0 | ok |
| 1 | problems found: QA errors, skipped translation entries, plugins.js not patched, stale batches |
| 2 | usage or config error |
| 3 | input data cannot be read or parsed |
| 4 | refused for safety; nothing was written |
| 5 | unexpected error (`--debug` shows the traceback) |

## ローカル UI（v0.3.0）

v0.3.0 から実在するローカル UI `kotoba ui` があります。画面は 5 段階——ゲームを選ぶ → 文字を抽出する → 翻訳 →
検査 → 中国語版を生成する——で、翻訳と検査の中に翻訳ワークベンチを
埋め込んでいます。一度に扱うのは 1 プロジェクトだけで、既存の CLI
コマンドも残ります。v0.3.1 でデスクトップソフトらしいレイアウトに
なりました：左の 5 段階に各段階の結果を直接表示し、ワークベンチは
3 カラム（バッチ／項目／現在の項目の編集と検査）、下部ステータスバーに
進捗と QA 結果、モデル接続は右側ドロワーです。デスクトップ版はページの
ハートビートでウィンドウが開いているか判断し、ウィンドウを閉じると
ローカルサーバーも終了します。

```bash
kotoba ui
kotoba ui --project path/to/game
kotoba ui --port 8765 --no-browser
```

既定では空いているポートを選んでブラウザを開きます。`--project` で
ゲームフォルダを直接開き、`--port` でポートを指定し、`--no-browser`
ではアドレスを表示するだけです。サーバーは `127.0.0.1` にだけ
バインドし、ローカルネットワークで待ち受ける選択肢はありません。
Python 標準ライブラリで実装されているため、コアにサードパーティ依存は
ありません。展開・復号はせず、画像内テキストも扱いません。

翻訳ステップでは、自分のモデルに接続できます。OpenAI Chat Completions
互換クライアント 1 つで、DeepSeek、通義千問（百煉）、Kimi、智譜 GLM、
豆包（火山方舟）、MiniMax、Ollama、LM Studio、llama.cpp、カスタムの
プリセットを用意し、アドレスとモデル名は変更できます。小さい単位で送り、
保存済みを飛ばして再開でき、キャンセルもできます。返答は ID で原文
バッチに照合し、漏れ・重複・形式不正の項目は未翻訳のまま残り、生成前の
QA もそのままです。API Key はその実行の間だけページのメモリにあり、
保存されません。公網は https 必須で、http はこのコンピューターまたは
プライベートネットワーク専用です。クラウド API ではゲームテキストが
入力したサービスへ送られ、その料金がかかります。内容審査で拒否された
行は未翻訳として残ります。ファイルの入出力も残ります。実在する事業者の
Key は事業者ごとに検証していません。Windows の検証範囲は上の
デスクトップ版の節を参照してください。macOS は実機未検証です。

## 制限

- ローカル UI（`kotoba ui`）は一度に 1 プロジェクトだけを扱います。コマンドラインも残ります。
- 主に日本語→中国語向けです。原文言語の判定は日本語固定で、バッチのフィールドは `jp`/`zh`、残留かなチェックもこの前提です。
- 未知のプラグインのパラメータの意味は自動では判断できません。プラグインのパラメータにだけ現れ、キー名が既知リストにない識別子は、訳されてしまう可能性があります。`--keep-keys` やパッチ表の `plugin_scope` で絞り込み、先に `--dry-run` で件数を確認してください。
- MV のプラグインコマンド（356）の引数部分は、まとめて 1 件のテキストとして扱います。
- スクリプト（355/655、111 の条件、122 のスクリプトオペランド）は抽出しません。122 はパッチ表による置換のみです。
- 標準外の `data/*.json`（プラグイン独自データ）は抽出せず、そのままコピーします。`System.json` は既知の表示テキスト項目だけを対象にします。
- プラグイン独自の制御文字は内蔵表にありません。`[...]` パラメータ付きの英字制御文字は名前とパラメータで比較しますが、それ以外の書式は解釈できません。
- T 番号は位置に基づくため、ゲーム更新後は `kotoba remap` が必要です。
- 複数ファイルの置き換えはトランザクションではありません。プロセスが強制終了された場合、新旧のファイルが混在し `.kotoba-backup-*` ディレクトリが残ることがあります。
- 開発実機は Linux（Python 3.12）で、CI は Ubuntu 上で Python 3.10–3.12 を実行します。Windows ではメンテナーが実機でデスクトップテストパッケージの起動とウィンドウのライフサイクルだけを確認しており、翻訳ワークフロー全体とフォントのサブセット化は Windows 実機で項目ごとに検証していません。macOS は実機未検証です。

## デモ

`demo/` には自作の極小 MZ プロジェクト——『村口の勇者』がリンゴを
買うだけの話——が付属します。名前ボックス、選択肢、MZ/MV の
プラグインコマンド、`plugins.js` のネストしたパラメータ、名前・
二つ名・プロフィールの変更コマンド、`System.json` の用語、制御文字を
カバーし、抽出してはいけないスイッチ名や BGM ファイル名も含みます。
参照訳付きで、`tests/` がこれを使ってパイプライン全体のゴールデン
テストを実行します。

## ロードマップ（計画であり、現在の機能ではありません）

- v0.1、v0.2——リリース済み
- v0.3.0——ローカル UI＋任意のモデル接続、v0.2.1 安全パッチを含む
- v0.3.1——デスクトップ画面＋Windows x64 ポータブルパッケージ（現在の版）
- v0.3.x——クロスプラットフォーム CI、PyPI 公開、出力形式の保持
- v0.4——プラグインルールライブラリ＋`inspect` リスク診断＋オフライン HTML レポート
- v0.4.x——安定キー、言語ペア、CSV / ParaTranz / PO 互換
- v0.6——サブスク型 Agent 向け翻訳レイヤー（バッチ受け渡し、回収照合、用語ロック；本体はモデルに依存しない）
- v1.1——画像内テキストのローカライズモジュール（UI 画像）

## ライセンス

MIT
