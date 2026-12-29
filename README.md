# PDF preprocessing

Community Edition は無料の Codex スキルと CLI として全機能を維持します。Pro は同じエンジンを使う有料デスクトップアプリの構想です。 [Roadmap / 开发计划 / 開発方針](ROADMAP.md) · [Dependencies / 依赖 / 依存関係](DEPENDENCIES.md) · [AGPL-3.0](LICENSE)

[English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](#日本語) · [Download ZIP / 下载 / ダウンロード](pdf-preprocessing-agpl.zip) · [Known issues / 已知问题 / 既知の問題](#known-issues)

**Validation / 测试记录 / 検証記録** — [English](validation.en.md) · [简体中文](validation.zh-CN.md) · [日本語](validation.md)

**License / 许可证 / ライセンス** — [GNU AGPL-3.0-only](LICENSE) · Tesseract language data / 语言数据 / 言語データ — Apache-2.0

## v21の検証結果

実際のPDF 3件をローカルで処理しました。全ページを144 dpiの画像で読む場合と比べた入力トークンの推定削減率です。

| 資料 | ページ数 | 全文＋一覧画像 | 全候補の拡大込み |
|---|---:|---:|---:|
| 図形科学の講義スライド | 31 | 83.8% | 13.6% |
| 中国語の二段組論文 | 4 | 33.0% | 28.8% |
| CADの実習教材 | 23 | 55.1% | 15.9% |

右端の列は、全文と一覧画像に加え、検出したすべての候補を144 dpiで拡大した場合です。切り出せない箇所はページ全体を含めます。通常は質問に必要な箇所だけを拡大します。

図形科学では背景画像をOCR対象から外し、31ページ中30ページで元の文字層を活用しました。中国語論文は4ページとも文字層から本文を取得し、欄外のロゴと表を個別に切り出しました。回帰テストと合成PDFのレイアウト検証は通過しました。

Markdownは `o200k_base` で計数し、画像は GPT-5.6 Sol の高精細モードの計算式で推定しました。実際の利用量、回答の正確さ、中国語の画像OCR精度はこの表の測定対象外です。詳しくは[検証記録](validation.md)をご覧ください。

## Known issues

**Help wanted / 欢迎协助排查 / 検証協力募集** — [Chinese OCR errors / 中文错字漏字 / 中国語の誤字・脱字 (#1)](https://github.com/Jerry30831/pdf-preprocessing/issues/1)

On the synthetic samples, Chinese OCR sometimes drops or substitutes characters. For example, 北京的气温明显上升 became 北京的气温明上升. The table shows character error rates excluding whitespace for these samples only.

在合成样本中，中文 OCR 有时会漏字或识别错字，例如“明显”被识别为“明”。下表是这些样本的字符错误率，计算时忽略空白。

合成資料の中国語 OCR では「明显」が「明」になるなどの誤字・脱字が残ります。下表はこの資料に限った文字誤り率で、空白は除いています。

| Language / 语言 / 言語 | Vertical / 竖排 / 縦書き | Two columns / 双栏 / 二段 | Three columns / 三栏 / 三段 |
|---|---:|---:|---:|
| Simplified Chinese / 简体中文 / 簡体字 | 16% | 4% | 10.39% |
| Traditional Chinese / 繁體中文 / 繁体字 | 4% | 4% | 2.60% |

- **English** — Run the benchmark below and share the expected and observed text, font, DPI, OCR version and layout in [issue #1](https://github.com/Jerry30831/pdf-preprocessing/issues/1). For other bugs, [open an issue](https://github.com/Jerry30831/pdf-preprocessing/issues/new). Use synthetic or authorized examples only.
- **中文** — 请运行下面的测试，在 [问题 #1](https://github.com/Jerry30831/pdf-preprocessing/issues/1) 中提供预期文字、识别结果、字体、分辨率、OCR 版本和排版。其他问题请[新建 Issue](https://github.com/Jerry30831/pdf-preprocessing/issues/new)。请勿上传私人资料。
- **日本語** — 下のテストを実行し、期待する文字列、実際の出力、フォント、解像度、OCR のバージョン、レイアウトを [Issue #1](https://github.com/Jerry30831/pdf-preprocessing/issues/1) に共有してください。別の不具合は [新しい Issue](https://github.com/Jerry30831/pdf-preprocessing/issues/new) へ。個人資料の添付は避けてください。

**Regression tests / 回归测试 / 修正済みの再現例**

- [#2 Detached legends / 图例被裁掉 / 離れた凡例の欠落](https://github.com/Jerry30831/pdf-preprocessing/issues/2)
- [#3 Full-width headings / 跨栏标题 / 見出し付き段組み](https://github.com/Jerry30831/pdf-preprocessing/issues/3)

- [#4 Split digits / 数字被空格拆开 / 数値途中の空白](https://github.com/Jerry30831/pdf-preprocessing/issues/4) — needs retesting / 待复测 / 再検証募集中

## English

This Codex skill extracts PDF text locally, runs OCR for scans and mixed pages, and locates charts and tables for inspection. It preserves page numbers and coordinates. English, Japanese, Simplified Chinese and Traditional Chinese are supported. Check key quotations, numbers and units against the original. Dense diagrams and ambiguous layouts may require full-page inspection. Handwriting, mixed vertical and horizontal text, and complex formulas need further testing.

**Setup.** Download and extract the [ZIP](pdf-preprocessing-agpl.zip). Run the commands below from the extracted project directory. The ZIP includes the skill, language models, tests and benchmarks. For the latest source, run `python prepare.py --out work/build` from the repository root. For Codex, install the extracted skill/pdf-preprocessing directory in your skills folder.

Use Python 3.10+ with Tesseract on PATH or install the Python binding with `python -m pip install tesserocr==2.13.0`. The default workflow runs locally. Only enable the optional MinerU upload with explicit permission for the document. See the [validation report in Japanese](validation.md).

## 简体中文

这个 Codex 技能在本地提取 PDF 文字，对扫描件和图文混合页面进行 OCR，并定位图表，保留原页码和坐标。支持简体中文、繁体中文、日语和英语。请对照原文核实重要引文、数字和单位。密集图表或布局不明确时需要查看整页。手写内容、横竖混排和复杂公式仍需更多测试。

**安装。** 下载并解压 [ZIP](pdf-preprocessing-agpl.zip)，在解压后的项目目录中执行下方命令。压缩包包含技能、语言模型、测试和基准脚本。获取最新源码后，在仓库根目录运行 `python prepare.py --out work/build`。使用 Codex 时，将解压后的 skill/pdf-preprocessing 放入技能目录。

需要 Python 3.10 以上版本和 Tesseract，也可以用 `python -m pip install tesserocr==2.13.0` 安装 Python 绑定。默认在本地处理，只有在明确获得文件上传许可后才启用 MinerU。查看[日文测试记录](validation.md)。

## Quick start / 快速开始 / 実行例

```sh
python -m pip install -r requirements.txt
python tests/smoke.py
python tests/regressions.py
python skill/pdf-preprocessing/scripts/preprocess.py input.pdf --out work/input.md --ocr-lang chi_sim+eng
python benchmarks/layout.py
```

**OCR languages / 识别语言 / OCR 言語** — English `eng` · 日本語 `jpn+eng` · 简体中文 `chi_sim+eng` · 繁體中文 `chi_tra+eng`

## 日本語

Codex 向けのローカル PDF 前処理スキルです。日本語・中国語・英語の OCR、ページ単位の検索、図表の切り出しを組み合わせて、原本のページ番号と座標を保持します。

[配布 ZIP](pdf-preprocessing-agpl.zip) · [検証記録](validation.md)

## 導入

配布 ZIP にスキル本体、言語モデル、テスト、ベンチマークを含めています。リポジトリ直下の Python ファイルが開発用のソースです。ZIP を展開して、Python 3.10 以上の環境で以下を実行します。スキルとして使う場合は `skill/pdf-preprocessing` を Codex のスキルディレクトリに配置します。入力 PDF と出力は別の作業フォルダに置いてください。

## 最新版の取得と修正の提案

配布 ZIP は AGPL-3.0 のライセンス文を含むスナップショットです。最新版を試す場合は、以下の手順で公開ソースから組み立てます。ビルドは既存の出力先を上書きせず、ZIP と言語モデルのハッシュを照合します。

```sh
git clone https://github.com/Jerry30831/pdf-preprocessing.git
cd pdf-preprocessing
python -m pip install -r requirements.txt
python prepare.py --out work/build
python work/build/tests/smoke.py
python work/build/tests/regressions.py
python work/build/benchmarks/layout.py
```

更新時はリポジトリのルートで `git pull --ff-only` を実行し、`python prepare.py --out work/next` のように新しい出力先を指定します。検証後、既存のスキルをバックアップしてから、新しく生成した `skill/pdf-preprocessing` に入れ替えてください。

修正はフォークの作業ブランチで行い、リポジトリ直下のソースを編集してください。新しい出力先に再ビルドし、スモークテストと合成ベンチマークを実行して、対象 Issue と修正前後の結果をプルリクエストに記載してください。個人資料や生成物は含めず、必要なら合成テストを追加してください。

## 日本語の実行例

Python 3.10 以上、Tesseract 本体、Python 依存パッケージが必要です。Tesseract の導入方法は OS に応じて確認してください。公式の fast OCR データ（英語、日本語、簡体字、繁体字）は同梱済みです。

```sh
python -m pip install -r requirements.txt
python tests/smoke.py
python tests/regressions.py
python skill/pdf-preprocessing/scripts/preprocess.py input.pdf --out work/input.md --ocr-lang jpn+eng
python benchmarks/measure.py input.pdf work/input.md
```

日本語は `jpn+eng`、簡体字中国語は `chi_sim+eng`、繁体字中国語は `chi_tra+eng`。OCR には Tesseract 本体または Python バインディングが必要です。ネットワークへの PDF アップロードは禁止が既定で、MinerU クラウドの利用は個別の明示許可があるときに限ります。

計測スクリプトはテキスト用トークナイザーで Markdown を数え、画像コストは過去の計測条件で推定します。ChatGPT の利用上限や実際の API 請求を測るものではありません。また、図の意味理解の正しさを測るものでもありません。

## データ管理

個人的な PDF・抽出結果・画像・認証情報や private ディレクトリは公開しないでください。Tesseract 言語モデルの原ライセンスとチェックサムを保持しています。

## 追加機能

Tesseract 本体の代わりに `python -m pip install tesserocr==2.13.0` を使えます。検証環境は Windows、Python 3.12、Tesseract 5.5.4。CLI が PATH にあればそちらを優先します。Windows で出力文字化けがある場合は Python の UTF-8 モードを有効にしてください。

```sh
python skill/pdf-preprocessing/scripts/search.py work/input.md "気温" "温度" --limit 8
python skill/pdf-preprocessing/scripts/visual_inventory.py input.pdf --outdir work/input.visual --detail-pages 2,5
python benchmarks/synthetic.py
```

- 検索は正規化した文字列の部分一致です。引用は原文を照合してください。包括的な要約は全対象ページを確認します。
- 図表は概観確認後、必要なページのみ PNG を生成します。座標は表示ページの左上原点、単位は pt。回転、密な描画、注釈、画像だけのページなどは全体を返します。手書きや離れた凡例などは原本で確認してください。同じ PNG の再利用時もページごとの文脈を確認します。
- 画像と文字層が混在するページには全体 OCR を追加します。重複に注意してください。明確な列間の空白がある多段組を左から右へ分割します。縦書きの日本語・中国語は細長い文字列を検出して専用モデルと PSM 5 を使用します。手動指定は `--vertical` です。言語は `--ocr-lang` で指定します。OCR の平均単語信頼度が 50 未満、または文字数不足の場合は未解決として扱います。信頼度は正解率ではありません。数字間の空白は保持し、マニフェストの split_digits で照合を促します。
- 同じ出力先で並列実行せず、言語モデルを更新した場合は `--refresh` を使ってください。作業ディレクトリは入力ごとに分けます。
- 合成ベンチマークの初回は tiktoken の辞書取得にネットワークが必要な場合があります。計測はローカルで行います。

## ライセンス

本プロジェクトの独自コードと文書は [GNU AGPL-3.0-only](LICENSE) で提供します。同梱の Tesseract 言語データは Apache-2.0 のままです。PyMuPDF には AGPL または商用ライセンスの条件が別途適用されます。

## 合成資料での検証

```sh
python benchmarks/layout.py
python benchmarks/layout.py --sim-font C:/Windows/Fonts/msyh.ttc --tra-font C:/Windows/Fonts/msjh.ttc
```

縦書き・二段組・三段組の各言語の文字誤り率、列の順序、数値と単位の一致を表示します。グラフと表の範囲、凡例、注釈や密な図の全ページ表示も確認します。中国語では字形の違いによって誤字・脱字が残ります。縦書きで信頼度が低い場合は縮尺を変えて再試行し、結果の相違を記録します。数値や引用は原本を照合してください。

同梱の縦書きモデルは [Tesseract tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) の jpn_vert、chi_sim_vert、chi_tra_vert です。言語データの Apache 2.0 ライセンスと SHA256SUMS を同梱しています。
