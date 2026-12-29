# PDF preprocessing

Community Edition keeps all existing features free for Codex and CLI users. Pro is a proposed paid desktop app using the same engine. [Roadmap / 开发计划 / 開発方針](ROADMAP.md) · [Dependencies / 依赖 / 依存関係](DEPENDENCIES.md) · [AGPL-3.0](LICENSE)

[日本語](README.md) · [简体中文](README.zh-CN.md) · [Validation](validation.en.md) · [Known issues](https://github.com/Jerry30831/pdf-preprocessing/issues)

This Codex skill extracts text locally, runs OCR on scanned and mixed pages, and locates charts and tables. It keeps original page numbers and coordinates. It supports English, Japanese, Simplified Chinese and Traditional Chinese. The default workflow makes no document uploads. Only use the optional MinerU fallback with explicit permission for the document.

## v21 validation results

We processed three real PDFs locally. The table shows estimated input token savings relative to reading every page as a 144 dpi image.

| Document | Pages | Full text + overview sheets | Including all detail views |
|---|---:|---:|---:|
| Geometry lecture slides | 31 | 83.8% | 13.6% |
| Two-column Chinese research article | 4 | 33.0% | 28.8% |
| CAD workbook | 23 | 55.1% | 15.9% |

The last column adds a 144 dpi view of every flagged region to the full text and overview sheets. It includes full pages when cropping is unavailable. In normal use, only details relevant to the question need enlargement.

For the slides, excluding background images from OCR let us use native text on 30 of 31 pages. For the article, we extracted body text from the PDF text layer on all four pages and cropped the margin logos and table separately. The regression suite and synthetic PDF layout benchmark passed.

We counted Markdown tokens with `o200k_base` and estimated image tokens using the GPT-5.6 Sol high-detail formula. These figures measure neither actual usage nor answer accuracy or Chinese image OCR accuracy. See the [validation report](validation.en.md).

## Install and update

Use Python 3.10+ and Tesseract on PATH, or install the Python binding with `python -m pip install tesserocr==2.13.0`. Download the [distribution](pdf-preprocessing-agpl.zip) and extract it, or clone this repository and run the following from its root for the latest source:

```sh
git clone https://github.com/Jerry30831/pdf-preprocessing.git
cd pdf-preprocessing
python -m pip install -r requirements.txt
python prepare.py --out work/build
cd work/build
python tests/smoke.py
python tests/regressions.py
python benchmarks/layout.py
```

For updates, run `git pull --ff-only` at the repository root and build to a fresh directory using `python prepare.py --out work/next`. The builder uses the current scripts and checks the bundled ZIP and language model hashes. Copy the resulting `skill/pdf-preprocessing` to your Codex skills directory after backing up any existing installation. The build never overwrites an existing directory.

## Use

From the extracted project or build directory:

```sh
python skill/pdf-preprocessing/scripts/preprocess.py input.pdf --out work/input.md --ocr-lang eng
python skill/pdf-preprocessing/scripts/search.py work/input.md "temperature" --limit 8
python skill/pdf-preprocessing/scripts/visual_inventory.py input.pdf --outdir work/input.visual --detail-pages 2,5
```

Use `jpn+eng`, `chi_sim+eng` or `chi_tra+eng` for Japanese, Simplified or Traditional Chinese. Use `--pages 3-8,12` for selected pages and `--vertical` for known vertical writing. For irregular layouts compare `--psm 3` and `--psm 6` with separate outputs. Use `--refresh` after changing models. Avoid concurrent writes to one output.

Check unresolved pages, low confidence, split digits and potentially overlapping native/OCR text in the manifest. Inspect relevant overview sheets and full pages when crops omit context. Verify quotes, units and figures against the original. Search excerpts are normalized.

## Contribute

See [validation](validation.en.md) and [open issues](https://github.com/Jerry30831/pdf-preprocessing/issues). Chinese OCR can drop characters or split digits. The regression tests cover detached legends and spanning headings. Please reproduce a case with synthetic data, edit the root sources, rebuild into a new directory, run the smoke test and benchmark, and submit a pull request with before/after results. Never attach private files. The project code and documentation are licensed under [GNU AGPL-3.0-only](LICENSE). The language data retain their Apache 2.0 license. Review PyMuPDF's AGPL or commercial terms separately.
