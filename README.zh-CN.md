# PDF 预处理

社区版继续免费提供所有现有的 Codex 和 CLI 功能。Pro 是计划中的付费桌面应用，采用同一处理引擎。 [Roadmap / 开发计划 / 開発方針](ROADMAP.md) · [Dependencies / 依赖 / 依存関係](DEPENDENCIES.md) · [AGPL-3.0](LICENSE)

[日本語](README.md) · [English](README.en.md) · [测试记录](validation.zh-CN.md) · [已知问题](https://github.com/Jerry30831/pdf-preprocessing/issues)

这个 Codex 技能在本地提取 PDF 文字，对扫描件和图文混合页面进行 OCR，并定位图表，保留原页码和坐标。支持英语、日语、简体中文和繁体中文。默认在本地处理文件。只有明确获得该文件的上传许可后，才能使用可选的 MinerU 云端处理。

## v21 测试结果

我们在本地处理了三份实际使用的 PDF。下表以将每页作为 144 dpi 图像读取为基准，列出输入 token 的预计节省比例。

| 文档 | 页数 | 全文＋缩略图 | 加上所有候选区域的放大图 |
|---|---:|---:|---:|
| 图形科学课程幻灯片 | 31 | 83.8% | 13.6% |
| 中文双栏论文 | 4 | 33.0% | 28.8% |
| CAD 实训手册 | 23 | 55.1% | 15.9% |

最后一列在全文和缩略图的基础上，加入所有候选区域的 144 dpi 放大图。无法单独裁剪时计入整页图像。日常使用时，只需放大与问题相关的部分。

幻灯片的背景图已排除在 OCR 范围之外，31 页中有 30 页利用了原有文字层。中文论文的 4 页正文均从文字层提取，页边标志和表格分别裁剪。回归测试和合成 PDF 版面测试均已通过。

Markdown 的 token 数用 `o200k_base` 计算，图像的 token 数按 GPT-5.6 Sol 高细节模式的公式估算。表中数据不代表实际用量、回答准确率或中文图像 OCR 准确率。详情见[测试记录](validation.zh-CN.md)。

## 安装与更新

使用 Python 3.10 以上版本，安装 Tesseract 并将其加入 PATH，或运行 `python -m pip install tesserocr==2.13.0` 安装 Python 绑定。可以下载并解压 [发布包](pdf-preprocessing-agpl.zip)，也可以通过以下命令从仓库最新源码构建。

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

更新时在仓库根目录运行 `git pull --ff-only`，再使用 `python prepare.py --out work/next` 构建到新目录。构建脚本使用当前源码，并核对 ZIP 和语言模型的哈希值。备份已有版本后，将生成的 `skill/pdf-preprocessing` 复制到 Codex 技能目录。脚本不会覆盖已有目录。

## 使用方法

在解压后的项目或构建目录中运行：

```sh
python skill/pdf-preprocessing/scripts/preprocess.py input.pdf --out work/input.md --ocr-lang chi_sim+eng
python skill/pdf-preprocessing/scripts/search.py work/input.md "温度" --limit 8
python skill/pdf-preprocessing/scripts/visual_inventory.py input.pdf --outdir work/input.visual --detail-pages 2,5
```

简体中文使用 `chi_sim+eng`，繁体中文使用 `chi_tra+eng`，日语使用 `jpn+eng`，英语使用 `eng`。用 `--pages 3-8,12` 指定页面，用 `--vertical` 指定竖排。复杂排版可分别使用 `--psm 3` 和 `--psm 6` 并比较输出。更换模型后使用 `--refresh`，避免同时写入同一文件。

检查清单中的未解决页面、低置信度、数字间空格和原文与 OCR 的重复内容。查看概览图，裁剪范围缺失上下文时检查整页。搜索结果经过规范化处理，重要引文、数值、单位和图表含义需核对原文。

## 参与改进

参考[测试记录](validation.zh-CN.md)和[问题列表](https://github.com/Jerry30831/pdf-preprocessing/issues)。已知问题包括中文错字漏字和数字被空格拆开。回归测试涵盖远离图表的图例和跨栏标题。请用合成样本复现，在仓库根目录修改源码，重新构建并运行测试，在拉取请求中提供修改前后的结果。请勿上传私人资料。项目原创代码和文档采用 [GNU AGPL-3.0-only](LICENSE) 许可证。语言模型保留 Apache 2.0 许可证，PyMuPDF 的 AGPL 或商业许可条款需单独确认。
