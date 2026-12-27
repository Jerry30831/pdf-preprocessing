# Community Edition and Pro Edition

## Community first

Community Edition remains a free Codex skill and CLI under GNU AGPL-3.0-only. Keep all existing features available, including local OCR, visual review, page selection, search, caching and the optional authorized fallback. Do not remove features or impose limits to drive sales. Welcome issues, pull requests and collaboration. Maintain Japanese, English and Chinese documentation with each release.

1. Fix bugs and improve OCR accuracy. Prioritize reading order, numbers, units and missing visual context. Reproduce failures with synthetic fixtures and run the smoke and layout tests before merging.
2. For real-document evaluation, use only authorized material. Keep private PDFs and derived files outside the repository. Prefer a synthetic reproducer for public issues. Compare character errors, reading order, number and unit matches, figure coverage, runtime and token estimates separately.

The user-facing CLI parses options and calls preprocess.process_pdf. Future desktop code should call this same function, with one output directory per document, and consume the manifest and visual inventory. Keep presentation and OS integration outside the engine. Ship Community fixes to Pro from the same tested revision. Never upload PDFs by default.

## Pro concept

The proposed paid Windows and macOS desktop application targets people without programming experience. Candidates include drag and drop, batch conversion, estimated token savings, before/after comparison, automatic OCR language detection, figure previews, agent-specific output and simple installation and updates. Label estimated savings and explain the baseline. These are proposals, not shipped features. Start with a small UI prototype after Community quality checks.

Initial paid distribution will follow AGPL-3.0, with corresponding source, build and installation instructions, license notices and access to the exact distributed revision. Preserve the rights of existing AGPL users. For modified network services, offer corresponding source to remote users as required by section 13. See [dependency and rights review](DEPENDENCIES.md).

## Contributions and rights

Accept contributions under the project license. Ask for synthetic examples, test results and confirmation that contributors have the right to submit their work. Do not assume a pull request transfers copyright or authorizes a different license. Before offering non-public commercial terms, audit the rights for each contribution and dependency. Consider an explicit, prospective CLA only if needed, with clear disclosure of commercial reuse. Obtain permission from each applicable rights holder or replace the affected code. Keep existing AGPL distributions available under their original terms.

## 日本語

無料版は既存機能を維持し、Codex と CLI の不具合修正、OCR 精度、許諾済み資料での検証を優先します。Pro は共通処理を使う Windows・macOS 向けの有料アプリ構想です。初期は AGPL-3.0 で提供し、別ライセンスへの変更は権利者の許可を得てから検討します。

## 简体中文

社区版继续免费提供现有的 Codex 技能和 CLI 功能，优先修复缺陷、提高 OCR 精度并使用获许可的样本进行测试。Pro 计划采用同一引擎，面向 Windows 和 macOS 提供付费桌面应用，初期遵守 AGPL-3.0。采用其他许可证前须取得相关权利人的授权。

