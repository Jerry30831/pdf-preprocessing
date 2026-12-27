# PDF preprocessing roadmap

[日本語](#日本語) · [English](#english) · [简体中文](#简体中文) · [Dependencies and licenses](DEPENDENCIES.md)

## 日本語

**現在の開発対象は Community Edition です。** 無料の Codex スキルと CLI を GitHub で GNU AGPL-3.0-only のもと公開し、既存機能を維持します。有料化を理由に機能を削除したり、利用を制限したりしません。Issue、Pull Request、共同開発を歓迎し、日本語・英語・中国語の文書を更新します。

### 開発の優先順位

1. **不具合修正と OCR 精度**。中国語の誤字・脱字と数値途中の空白を優先します。修正時は合成資料で再現し、読順・単位・図表の欠落を回帰テストで確認します。
2. **実際の PDF での再現検証**。使用許諾を確認した資料で、入手元、版、SHA-256、対象ページ、正解データ、実行コマンド、環境とモデルを記録します。非公開資料や抽出物はリポジトリに入れず、公開可能な例で再現手順を共有します。
3. **トークン削減と処理時間**。同じページ範囲、解像度、モデル、精度条件で全ページ画像と比較します。文字の実測値と画像の推定値を分け、概観と詳細画像の費用も含めます。初回とキャッシュ利用時の所要時間を複数回測り、中央値を報告します。
4. **導入と更新の簡素化**。新規導入と既存環境からの更新を検証し、失敗時に前の版へ戻せる手順を整えます。
5. **GitHub 配布と共同開発**。ソース、配布 ZIP、変更履歴、検証結果を対応づけ、PR で再現手順と修正前後の結果を確認します。
6. **Pro の設計・開発は保留**。無料版の作業を続け、着手時期は別途判断します。

### 将来の構想と権利管理

Pro はプログラミングの知識を要しない Windows・macOS 向けの有料アプリ構想です。候補はドラッグ＆ドロップ、一括処理、トークン削減量の可視化、処理前後の比較、OCR 言語の自動判定、図表プレビュー、AI エージェント別の出力最適化、簡単な導入・更新です。

CLI と将来の GUI は共通の `preprocess.process_pdf` を使い、表示と OS 連携を分離します。無料版の修正は同じ検証済みリビジョンから取り込みます。PDF の処理は既定でローカルです。

初期の有料配布は AGPL-3.0 に従い、対応するソース、ビルド・導入手順、ライセンス表示を提供します。改変版をネット経由で提供する場合は第13条に従います。将来の商用ライセンスや企業向けサービスは検討事項です。非公開版を検討する前に、PyMuPDF、Tesseract、その他の依存関係と貢献コードの権利を確認します。必要に応じて将来の貢献に対する CLA を検討します。権利者の許諾なく再ライセンスせず、既存の AGPL 版の利用者の権利を維持します。

**有料サービスの契約、商用ライセンスの購入、課金開始にはそれぞれ事前にプロジェクト所有者の明示的な承認が必要です。**

## English

**Community Edition is the current development focus.** Keep the free Codex skill and CLI on GitHub under GNU AGPL-3.0-only. Preserve every existing feature without paywalls or restrictions to encourage sales. Welcome issues, pull requests and collaboration. Maintain Japanese, English and Chinese documentation.

### Priorities

1. Fix bugs and improve OCR, starting with Chinese character errors and split digits. Reproduce failures with synthetic fixtures and check reading order, units and figure coverage.
2. Benchmark authorized real PDFs. Record provenance, version, SHA-256, pages, reference answers, commands, environment and models. Keep private files and extracts outside the repository and share permitted reproductions.
3. Measure token savings and runtime against full-page images at matched scope, resolution, model and accuracy. Separate measured text counts from image estimates, including overviews and detail crops. Report median cold and cached times across repeated runs.
4. Simplify installation and updates. Test fresh installs, upgrades and rollback.
5. Improve GitHub distribution and collaboration. Link source revisions, ZIPs, changelogs and results. Review reproductions and before/after tests in pull requests.
6. Defer Pro design and development. Continue Community work and decide separately when to begin.

### Future concept and rights

Pro is a proposed paid Windows and macOS desktop app for non-programmers. Candidates include drag and drop, batch processing, token savings visualization, before/after comparisons, OCR language detection, figure previews, agent-specific output and easy installation and updates.

Keep the CLI and future GUI separate from the shared `preprocess.process_pdf` engine. Use the same tested revision to carry Community fixes into Pro. Processing is local by default.

Initial paid distribution would follow AGPL-3.0 with corresponding source, build and installation instructions and notices. Follow section 13 for modified network services. Commercial licensing and enterprise services are future options. Before a proprietary edition, audit rights to PyMuPDF, Tesseract, all other dependencies and contributions. Consider a prospective CLA if needed. Obtain permission from rights holders before relicensing and preserve existing AGPL users’ rights.

**Paid service contracts, commercial license purchases and starting billing each require explicit advance approval from the project owner.**

## 简体中文

**当前优先开发社区版。** 在 GitHub 上按 GNU AGPL-3.0-only 免费提供 Codex 技能和 CLI，保留全部现有功能，不因收费而删减或限制功能。欢迎提交 Issue、Pull Request 和参与协作，持续维护日语、英语和中文文档。

### 开发顺序

1. 修复缺陷并提高 OCR 准确率，优先处理中文错字、漏字和数字被空格拆开的问题。用合成样本复现，检查阅读顺序、单位和图表完整性。
2. 使用获许可的真实 PDF 进行可复现测试。记录来源、版本、SHA-256、页码、参考答案、命令、环境和模型。私人文件及提取结果保存在仓库外，公开可分享的复现步骤。
3. 在页码范围、分辨率、模型和准确率条件一致时，与整页图像比较 token 节省量和处理时间。区分文字实测值和图像估算值，计入概览和细节图。多次测量首次运行和缓存命中的耗时，报告中位数。
4. 简化安装和更新，验证首次安装、升级和回滚。
5. 完善 GitHub 发布和协作流程，关联源码版本、ZIP、变更记录和测试结果，在 PR 中核对复现步骤及修复前后结果。
6. 暂缓 Pro 的设计和开发。继续社区版工作，另行决定启动时间。

### 未来构想与权利管理

Pro 计划成为面向无需编程知识的用户的 Windows 和 macOS 付费桌面应用。候选功能包括拖放、批量处理、可视化 token 节省量、处理前后对比、自动识别 OCR 语言、图表预览、针对不同 AI 代理优化输出，以及简易安装和更新。

CLI 和未来的 GUI 共用 `preprocess.process_pdf` 引擎，界面和系统集成独立于引擎。通过同一经过测试的版本将社区版修复同步到 Pro。默认在本地处理文件。

初期付费发布遵守 AGPL-3.0，提供对应源码、构建与安装说明及许可证声明。修改后的网络服务遵守第13条。未来可考虑商业许可和企业服务。推出闭源版本前，审查 PyMuPDF、Tesseract、其他全部依赖及贡献代码的权利。必要时考虑面向未来贡献的 CLA。未经权利人授权不得重新许可，保留现有 AGPL 用户的权利。

**签约付费服务、购买商业许可证和开始收费均须事先获得项目所有者的明确批准。**
