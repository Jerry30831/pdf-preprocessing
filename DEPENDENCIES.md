# Dependency and licensing inventory

Scope: source distribution and the Windows Python 3.12 test environment. Versions below are observed versions, not a lockfile. The ZIP ships source, documentation, skill metadata, an icon and trained data. It does not bundle Python, wheels or executables. Recheck the exact target artifacts before shipping an installer.

| Component | Role | License or terms |
|---|---|---|
| Project code and documentation | Community and initial Pro | [GNU AGPL-3.0-only](LICENSE) |
| [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html) 1.26.6 and MuPDF | Core PDF processing | AGPL-3.0 or Artifex commercial terms |
| Pillow 13.0.0 | Image processing | MIT-CMU |
| [Tesseract](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE) 5.5.4 | Local OCR | Apache-2.0 |
| [tesserocr](https://github.com/sirfz/tesserocr) 2.13.0 | Optional Python binding | MIT |
| [Leptonica](https://github.com/DanBloomberg/leptonica/blob/master/leptonica-license.txt) 1.87.0 | OCR image library | BSD-2-Clause |
| [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | Bundled eng, jpn, chi_sim, chi_tra and three vertical models | Apache-2.0. Retain assets/tessdata/LICENSE and SHA256SUMS. Vertical files from 4.1.0. |
| CPython 3.12 | Runtime and standard library | PSF licensing and bundled notices |
| tiktoken 0.14.0 | Optional benchmark only | MIT. Check tokenizer data separately before redistribution. |
| regex 2026.12.28 | Benchmark dependency | Apache-2.0 AND CNRI-Python |
| requests 2.34.2 | Benchmark dependency | Apache-2.0 |
| certifi 2026.11.20 | Benchmark dependency | MPL-2.0 |
| charset-normalizer 3.5.3 | Benchmark dependency | MIT |
| idna 3.22 | Benchmark dependency | BSD-3-Clause |
| urllib3 2.8.1 | Benchmark dependency | MIT |
| MinerU | Optional remote API, explicit authorization only | Service terms require separate review before commercial integration. No SDK bundled. |

Python package licenses were checked against installed distribution metadata. The Windows tesserocr wheel also carries notices for bzip2, ca-certificates, giflib, ICU, krb5, Leptonica, Lerc, libarchive, libcurl, libdeflate, libiconv, libjpeg-turbo, liblzma, libpng, libpsl, libssh2, libtiff, libwebp, libxml2, zlib, LZ4, OpenJPEG, OpenSSL, Tesseract, UCRT, Visual C++ runtimes and zstd. Preserve the wheel's full licenses/.wheel-licenses directory. A notice does not prove a component is shipped.

## Release checks

- For each Windows and macOS build, inventory the actual binaries, transitive libraries, installer, updater, GUI framework and fonts. Record versions, hashes, origin, license texts, notices and redistribution conditions. Native dependencies of Pillow and MuPDF and the prospective GUI stack still require platform-specific review. Do not bundle the test fonts.
- For AGPL distribution, provide the exact corresponding source, license and notices, modification history, and scripts needed to build and install the distributed version. Check installation information obligations for applicable user products. Offer source to remote users of a modified network service as required by section 13. See [AGPL v3](https://www.gnu.org/licenses/agpl-3.0.html).
- A closed commercial edition requires a separate rights review. Obtain applicable Artifex commercial rights or replace the dependency, clear rights to project code and external contributions, and review all other terms. A commercial dependency license alone does not grant rights to relicense contributors' work. See [ROADMAP.md](ROADMAP.md).
