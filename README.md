# PDF preprocessing

Codex 向けのローカル PDF 前処理スキルです。日本語・中国語・英語の OCR、ページ単位の検索、図表の切り出しを組み合わせて、原本のページ番号と座標を保持します。

[配布 ZIP](pdf-preprocessing.zip) · [検証記録](validation.md)

## 導入

配布 ZIP にスキル本体、言語モデル、テスト、ベンチマークを含めています。リポジトリ直下の Python ファイルは閲覧用です。ZIP を展開して、Python 3.10 以上の環境で以下を実行します。スキルとして使う場合は `skill/pdf-preprocessing` を Codex のスキルディレクトリに配置します。入力 PDF と出力は別の作業フォルダに置いてください。

## 実行例

Python 3.10 以上、Tesseract 本体、Python 依存パッケージが必要です。Tesseract の導入方法は OS に応じて確認してください。公式の fast OCR データ（英語、日本語、簡体字、繁体字）は同梱済みです。

```sh
python -m pip install -r requirements.txt
python tests/smoke.py
python skill/pdf-preprocessing/scripts/preprocess.py input.pdf --out work/input.md --ocr-lang jpn+eng
python benchmarks/measure.py input.pdf work/input.md
```

日本語は `jpn+eng`、簡体字中国語は `chi_sim+eng`、繁体字中国語は `chi_tra+eng`。OCR には Tesseract 本体または Python バインディングが必要です。ネットワークへの PDF アップロードは禁止が既定で、MinerU クラウドの利用は個別の明示許可があるときに限ります。

計測スクリプトはテキスト用トークナイザーで Markdown を数え、画像コストは過去の計測条件で推定します。ChatGPT の利用上限や実際の API 請求を測るものではありません。また、図の意味理解の正しさを測るものでもありません。

## データ管理

個人的な PDF・抽出結果・画像・認証情報や private ディレクトリは公開しないでください。Tesseract 言語モデルの原ライセンスとチェックサムを保持しています。スキル自体の公開ライセンスは未決定です。PyMuPDF 等の依存関係のライセンスも公開前に確認してください。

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

同梱した tessdata の LICENSE と SHA256SUMS を保持してください。PyMuPDF の AGPL または商用ライセンスの条件を確認し、依存関係のライセンス表を整備してください。

## 合成資料での検証

```sh
python benchmarks/layout.py
python benchmarks/layout.py --sim-font C:/Windows/Fonts/msyh.ttc --tra-font C:/Windows/Fonts/msjh.ttc
```

縦書き・二段組・三段組の各言語の文字誤り率、列の順序、数値と単位の一致を表示します。グラフと表の範囲、凡例、注釈や密な図の全ページ表示も確認します。中国語では字形の違いによって誤字・脱字が残ります。縦書きで信頼度が低い場合は縮尺を変えて再試行し、結果の相違を記録します。数値や引用は原本を照合してください。

同梱の縦書きモデルは [Tesseract tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) の jpn_vert、chi_sim_vert、chi_tra_vert です。言語データの Apache 2.0 ライセンスと SHA256SUMS を同梱しています。
