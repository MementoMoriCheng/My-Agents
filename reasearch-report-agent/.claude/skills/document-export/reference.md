# Document Export 参考说明

## 与 markdown-exporter 的关系

`markdown-exporter` 的 `md_to_docx` 采用 Pandoc 主路径：

1. 读取 Markdown 文本
2. 清理代码块包装等输入
3. 写入临时 `.md`
4. 调用 `pypandoc.convert_file`
5. 通过 `--reference-doc` 控制 Word 样式
6. 输出 `.docx`

本项目保留同样原则：正式 Word 交付优先 Pandoc；没有 Pandoc 时才走 `python-docx` 回退。

## 本项目的额外要求

- Mermaid 先渲染为图片，再交给 Word / PDF。
- PDF 优先使用 Playwright / Chromium 打印，WeasyPrint 只作为备用。
- 原始 `.md` 不覆盖，另生成 `.rendered.md`。
- 所有交付物必须在工作区根目录 `reports/`。
- PDF / DOCX 至少一个成功时导出命令返回 0。

## reference-doc（已实现）

- 文档画像模式：`extract_styles.py --report-id <id>` 或 `build_reference_doc.py` 生成 `workspace/state/<report_id>/pandoc-reference.docx`。
- `md_export.py` 从 `applied-style.yaml` 的 `export_constraints.pandoc_reference_docx` 或 `run-profile.yaml` 的 `report_id` 解析路径。
- 须安装 Pandoc；无 Pandoc 时 Word 走 python-docx 回退，**不会**应用 reference-doc。

## 后续可增强方向

- 增加 `validate_export.py`，检查图片、Word、PDF 和路径完整性。
- ~~python-docx 回退路径读取 reference-doc 字体~~ 已实现：`docx_fallback_styles.load_docx_fallback_theme`。
