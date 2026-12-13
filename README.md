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

一个纯 Python 的 RPG Maker MV/MZ 本地化工具（命令行加本地 UI，
见下）：抽取可译文本、
切分翻译包、机械质检、安全回填、裁剪字体。目标是不弄坏控制符、
不误翻插件标识符、不写坏 `plugins.js`，也不碰源工程。

## 适合谁，它到底做什么

KOTOBA FORGE 适合三类人：

- 把日文 RPG Maker MV/MZ 游戏汉化的民间汉化组；
- 想用 ChatGPT、Claude、Gemini 或人工翻译，自己翻一款游戏的人；
- 想把自己的 MV/MZ 游戏从日文做成中文版的独立开发者。

它负责翻译前后的工程活：找出台词、选项、物品名、系统术语和插件里的可见文字，去重并切成翻译包；检查漏译、错位和控制符；最后把译文写进一份新的构建目录，并可按用字裁剪字体。**它本体不带模型**：译文来自人，或你自己连接的本地模型／API（见本地 UI）；它也不解包、解密游戏，不处理图片里的文字。开始前，你需要一份有权处理、且能直接读取 `data/*.json` 与 `js/plugins.js` 的 MV/MZ 工程。普通玩家只想点一下就玩中文版的话，这个工具并不适合——你仍要自己准备模型或译文，并检查结果。

## 为什么

汉化最常见的炸机原因不是翻得不好，而是：`\V[1]` 控制符丢了、
拿来做事件名匹配的插件参数被当成台词翻了、`plugins.js` 被当纯文本
改坏了。这条管线就是冲着这几件事设计的：

- **共用遍历**——`extract` 与 `backfill` 共用同一份遍历代码，包括
  `js/plugins.js` 与插件命令参数里嵌套的 JSON；有测试逐槽位核对两边一致。
- **标识符保护**——已知的标识符键名（如 `TargetEventIdOrName`、`label`，
  可用 `--keep-keys` 追加）在任意嵌套深度都保留原文；插件参数的值若与
  台词、名字等正文同文，也默认保留原文并计数。未知插件的参数语义无法
  全自动判断，见“限制”。
- **结构化补丁**——`plugins.js` 只重写有译文的那一行，其余字节不动；
  改完整份重新解析，结构上只允许叶子字符串变化，否则不写出。
- **不碰源工程**——输出会落进源工程的 `data/`、`js/`、`img/`、`audio/`
  （或会覆盖输入文件）时，命令在写入前拒绝，退出码 4；没有绕过开关。
  回填先在暂存目录生成并校验全部文件，再逐个替换，失败时尽力恢复旧构建。
- **机械质检**——编号与原文双重对齐、空译、控制符守恒（按引擎规则切分，
  字母大小写不敏感，参数变化会报）、残留假名、乱码、术语漂移、
  指令污染、嵌套 JSON 结构。

## 管线

```
data/*.json ── extract ──▶ entries.json ── chunk ──▶ batch-001.json …
                                                          │
qa ◀── batch-001-zh.json … ── backfill ──▶ build/data/*.json + build/js/plugins.js
font-subset ──▶ charset.txt + subset fonts
```

## Windows 桌面版（v0.3.1）

Windows x64 用户可到 [GitHub Releases](https://github.com/honshihin/kotoba-forge/releases)
下载 v0.3.1 的 `KOTOBA-FORGE-v0.3.1-windows-x64.zip`，解压到普通
文件夹（中文名、带空格都可以），双击 `KOTOBA FORGE.exe` 就能用，
不用装 Python，也不用管理员权限。源码与命令行用法见下面的快速开始；
尚未发布到 PyPI。

- 界面由系统自带的 Microsoft Edge 显示，只在本机 `127.0.0.1` 运行，不是网站；没有 Edge 时会问你要不要改用默认浏览器。
- 包没有代码签名，SmartScreen 可能拦一次：只从本仓库下载时，点「更多信息 → 仍要运行」。
- 包内带 fontTools，TTF/OTF 可直接裁；WOFF2 需要 brotli，本包未带，暂裁不了。
- 验证范围说清：发布前的桌面测试包已由维护者在 Windows 实机确认启动与窗口生命周期没问题；Windows 上的完整翻译流程与字体裁剪尚未逐项实机验证，macOS 尚未实机验证，真实厂家 Key 也未逐家实测。

## 快速开始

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

1. 从源码安装（尚未发布到 PyPI）。不需要裁字体可以只装 `pip install -e .`；
   核心零第三方依赖，`font-subset` 需要 `fonttools`。
2. `extract` 抽取文本，`chunk` 切成每包 250 条的 `batch-NNN.json`。
3. 把每个 `batch-NNN.json` 交给人或外部 AI，翻成 `batch-NNN-zh.json`
   （保留 `id`/`kind`/`jp`，新增 `zh`；模板见 `docs/templates/`），然后跑
   `qa`。`jp` 必须保留，它是防止译文错位的校验依据。
4. `backfill --out build` 写出 `build/data/`、`build/js/plugins.js` 与
   `build/build-manifest.json`。`--out` 以 `data` 结尾时（如 `build/data`）
   就是数据目录本身，`plugins.js` 写到同级 `js/`。`游戏/build` 这类放在
   工程根下的构建目录可以用。
5. `font-subset` 按译文用字裁剪字体，不会覆盖输入字体。字体怎样接进游戏，
   取决于工程与插件，工具不会替你改字体配置。
6. 先复制一份游戏来测试，再把 `build/data/` 覆盖到副本的 `data/`；若生成了
   `build/js/plugins.js`，也覆盖到副本的 `js/plugins.js`。原工程始终留着不动，
   出问题时还能对照和重来。

用项目配置一键跑全程：

```bash
kotoba init
kotoba run
kotoba run --dry-run
kotoba remap --old work/batches --new work/batches-new --out work/batches-remapped
```

`kotoba init` 生成 `kotoba.toml`；`kotoba run` 依次抽取、分包、
（有译文时）质检、回填、裁字体；`--dry-run` 不写任何文件：抽取、分包检查、质检和回填预览照常运行，裁字体跳过。
游戏更新后编号会变，`run` 会停下并提示用 `kotoba remap` 把旧译文按原文
搬到新批次上，不会悄悄覆盖。

退出码：

| code | meaning |
|---|---|
| 0 | ok |
| 1 | problems found: QA errors, skipped translation entries, plugins.js not patched, stale batches |
| 2 | usage or config error |
| 3 | input data cannot be read or parsed |
| 4 | refused for safety; nothing was written |
| 5 | unexpected error (`--debug` shows the traceback) |

## 本地 UI（v0.3.0）

v0.3.0 起有真实的本地 UI：`kotoba ui`。界面按五步走——选游戏 → 抽文字 → 翻译 →
检查 → 生成中文版，翻译与检查里嵌翻译工作台；一次只处理一个项目，
原有 CLI 命令保留。v0.3.1 把界面改成桌面软件的样子：左侧五步直接
显示每步结果，翻译工作台三栏（翻译包／条目／当前条目编辑与检查），
底部状态栏常驻进度与检查结果，模型连接收进右侧抽屉；桌面版靠页面
心跳判断窗口还开着，关窗后本机服务随之退出。

```bash
kotoba ui
kotoba ui --project path/to/game
kotoba ui --port 8765 --no-browser
```

默认挑一个空闲端口并打开浏览器；`--project` 可直接打开游戏目录，
`--port` 指定端口，`--no-browser` 只打印地址、不打开浏览器。服务只绑
`127.0.0.1`，没有监听局域网的选项；用 Python 标准库实现，核心仍零
第三方依赖。UI 仍不解包、不解密，也不处理图片里的文字。

翻译步骤可以连接你自己的模型：一个 OpenAI Chat Completions 兼容接口，
预置 DeepSeek、通义千问（百炼）、Kimi、智谱 GLM、豆包（火山方舟）、
MiniMax、Ollama、LM Studio、llama.cpp 和自定义地址，地址与模型名都可改。
小批发送、断点续翻、可取消；回复按编号对回原文包，漏条、重复和不合格式
的条目保持未翻，生成前照样过 QA。API Key 只留在本次页面内存里，不落盘；
公网接口必须是 https，http 只用于本机或局域网模型。用云端 API 时游戏文本
会发给你填写的服务并按那家的价格计费，国内服务还可能有内容审核——被拦的
条目会单独留下。文件导入导出保留。尚未用真实厂家 Key 逐家实测；
Windows 的验证范围见上面桌面版一节，macOS 尚未实机验证。

## 限制

- 本地 UI（`kotoba ui`）一次只处理一个项目；命令行保留。
- 主要面向日译中：源语言检测按日文写死，批次字段是 `jp`/`zh`，残留假名检查也按此设计。
- 未知插件的参数语义不能全自动判断：只出现在插件参数里、键名又不在已知列表中的标识符仍可能被翻。请用 `--keep-keys` 或补丁表 `plugin_scope` 收紧，并先用 `--dry-run` 看统计。
- MV 插件命令（356）的参数尾部整段作为一条文本。
- 脚本（355/655、111 条件、122 脚本操作数）不抽取；122 只能用补丁表替换。
- 非标准的 `data/*.json`（插件自带数据）不抽取，回填时原样复制；`System.json` 只抽已知的可见文本字段。
- 插件自创的控制符不在内置表里；带 `[...]` 参数的字母控制符仍按名称与参数比较，其他写法无法识别。
- T 编号按位置生成，游戏更新后需要 `kotoba remap`。
- 回填的多文件替换不是事务：进程被强制终止时，可能留下新旧混合的文件和 `.kotoba-backup-*` 目录。
- 开发实机为 Linux（Python 3.12），CI 在 Ubuntu 上跑 Python 3.10–3.12；Windows 只由维护者实机确认过桌面测试包的启动与窗口生命周期，完整翻译流程与字体裁剪尚未在 Windows 实机逐项验证；macOS 尚未实机验证。

## 示例工程

`demo/` 随附一个自建极简 MZ 工程——《村口的勇者》买苹果——覆盖名字框、
选项、MZ/MV 插件命令、`plugins.js` 嵌套参数、改名/改称号/改简介指令、
`System.json` 术语与控制符，也包含不该被抽取的开关名与 BGM 文件名；
带参考译文，`tests/` 用它跑全链金标准测试。

## 路线图（计划，不是现有功能）

- v0.1、v0.2——已发布
- v0.3.0——本地 UI＋可选模型接口，含 v0.2.1 安全补丁
- v0.3.1——桌面界面＋Windows x64 便携包（当前版本）
- v0.3.x——跨平台 CI、PyPI 发布、输出格式保真
- v0.4——开放插件规则库＋`inspect` 风险体检＋离线 HTML 报告
- v0.4.x——稳定键、语言对放开、CSV / ParaTranz / .po 互通
- v0.6——订阅 Agent 友好的翻译层（分包递送、回收对齐、术语锁死；本体不绑任何模型）
- v1.1——图片文字本地化模块（UI 贴图）

## 许可

MIT
