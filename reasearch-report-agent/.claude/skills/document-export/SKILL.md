---
name: document-export
description: 专业文档导出能力。将 Markdown 稳定导出为 PDF / DOCX，处理 Mermaid 图片、rendered Markdown、路径纠偏、Pandoc 优先 Word、PDF 降级和导出校验。当需要将 Markdown 导出为 PDF/Word、处理 Mermaid 图表渲染、或检查交付文件时，必须使用本技能。
---

# Document Export

本 skill 负责 Markdown 报告交付导出。导出能力独立成 skill，工具命名清楚，Word 优先交给 Pandoc，样式通过模板或统一规则控制。

## 职责边界

- **负责**：`.md` → `.rendered.md` / `.pdf` / `.docx`，Mermaid → PNG，图片嵌入，路径纠偏，导出状态报告。
- **不负责**：报告内容撰写、事实检索、章节结构决策、Word 占位符模板填充。
- **所有最终交付物写入工作区根目录 `reports/`**。

## 调用方式

本 skill 以 `md_export.py` 为统一入口。调用步骤：

1. **传入 Markdown 路径**（建议位于 `reports/` 目录下，不在时会自动复制到该目录）。
2. **在 `.claude` 目录下执行** `python skills/document-export/scripts/md_export.py <md_path>`。
3. 脚本自动完成：Mermaid 渲染 → rendered.md 生成 → PDF + DOCX 导出。
4. 解析脚本输出的状态标签（`[OK]` / `[WARN]` / `[FAIL]`），向用户汇报结果。

> ⚠️ 工作目录必须是 `.claude/`，命令中的路径相对于 `.claude/` 编写（如 `../reports/xxx.md`）。如果当前不在 `.claude/` 下，先 `cd` 过去。

## 输入输出

| | 说明 |
|--|------|
| **输入** | Markdown 文件路径 |
| **输出** | PDF、DOCX、rendered Markdown（均写入 `reports/`） |
| **副作用** | `_assets/` 目录生成 Mermaid PNG 图片；PDF 调试 HTML 留在 `reports/` |
| **可选参数** | `--pdf-only` / `--docx-only` / `--skip-mermaid` / `--ignore-styles` / `--title` / `--author` |

---

## 命令

> ⚠️ **必须使用 `md_export.py` 统一入口。不要直接调用 `internal/` 目录下的脚本（`md_to_pdf.py`、`md_to_docx.py`），它们不处理 Mermaid 渲染，会导致流程图以代码块形式出现在输出中。**

在 `.claude` 目录下执行（命令中的路径相对于 `.claude/`，如 `../reports/xxx.md`）：

```bash
# 自动导出 PDF + Word（最常用）
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md

# 只导出 Word
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md --docx-only

# 只导出 PDF
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md --pdf-only

# 指定标题和作者
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md --title "报告标题" --author "作者名"

# 跳过 Mermaid 预处理（已有 .rendered.md 时）
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md --skip-mermaid

# 忽略 styles.md 配色，使用默认色
python skills/document-export/scripts/md_export.py ../reports/主题_report_YYYYMMDD.md --ignore-styles
```

> ⚠️ 内部脚本（`internal/md_to_pdf.py`、`internal/md_to_docx.py`）仅供 `md_export.py` 调用，不要直接使用。

---

## 工具优先级与降级策略

### Mermaid

| 优先级 | 工具 | 说明 |
|--------|------|------|
| 首选 | `@mermaid-js/mermaid-cli` (`mmdc` 或 `npx --yes @mermaid-js/mermaid-cli`) | 渲染为 PNG 嵌入文档；**未安装则 PDF/Word 无图** |
| 环境自愈 | `internal/_mermaid_env.py`（`md_export` 自动调用） | 将 `PUPPETEER_CACHE_DIR` 固定到 `workspace/.cache/puppeteer`，避免 Cursor 沙箱临时目录导致 Chrome 找不到；缺失时自动 `npx puppeteer browsers install` 并重试 |
| 回退 | 保留代码块 | 在 rendered.md 中保留原始 mermaid 代码块；**不写 Puppeteer 长堆栈**，仅一行可读说明 |
| 资产目录 | `reports/_assets/<与 .md 同名的目录>/` | 每份报告独立子目录；导出前清理该目录下旧 `mermaid_*.png` |

**智能体导出时**：只需运行 `md_export.py`（建议 `required_permissions: all` 以便下载 Chromium）。**不要**手动改 `PUPPETEER_CACHE_DIR` 或向用户粘贴 stderr。若仍失败，检查本机是否已安装 Node.js 与全局 `mmdc`。

### Word

| 优先级 | 工具 | 说明 |
|--------|------|------|
| 首选 | Pandoc (`--from gfm --standalone`) | 正式交付；文档画像模式下自动 `--reference-doc=workspace/state/<report_id>/pandoc-reference.docx` |
| 回退 | `python-docx` | 无 Pandoc 时使用；样式从 `pandoc-reference.docx` / `styles.md` 动态加载（见 `internal/docx_fallback_styles.py`），否则内置默认 |

### PDF

| 优先级 | 工具 | 说明 |
|--------|------|------|
| 首选 | Playwright / Chromium 打印 | 最佳 CSS 支持，图片/Mermaid/表格渲染效果好 |
| 回退 | WeasyPrint | Playwright 不可用时使用；Windows 可能缺 GTK，Linux 精简环境可能缺系统库 |

---

## 导出结果解读

脚本 stdout/stderr 输出状态标签，模型应按以下规则向用户汇报：

| 标签 | 含义 | 向用户汇报的措辞 |
|------|------|----------------|
| `[OK] Rendered Markdown:` | Mermaid 渲染成功，rendered.md 已生成 | 正常，无需特别说明 |
| `[OK] PDF:` | PDF 导出成功 | "PDF 已生成：`路径`" |
| `[OK] DOCX (pandoc):` | Word 导出成功（Pandoc） | "Word 已生成：`路径`" |
| `[OK] DOCX (python):` | Word 导出成功（python-docx 回退） | "Word 已生成（回退引擎）：`路径`，建议安装 Pandoc 以获得更好排版" |
| `[WARN] Mermaid 图表未渲染` | mmdc 不可用，保留了代码块 | "Mermaid 图表未渲染为图片，已在文档中保留代码。安装 `@mermaid-js/mermaid-cli` 后可重新导出" |
| `[WARN] Pandoc 不可用` | 无 Pandoc，使用了 python-docx | 包含在 DOCX (python) 中 |
| `[FAIL] PDF 导出失败` | Playwright 和 WeasyPrint 均不可用 | "PDF 导出失败。建议：① 安装 Playwright：`pip install playwright && python -m playwright install chromium`；② 或安装 WeasyPrint" |
| `[FAIL] DOCX 导出失败` | Pandoc 和 python-docx 均失败 | "Word 导出失败。建议安装 Pandoc 或 `pip install python-docx markdown`" |
| `[WARN] Markdown 不在工作区根目录` | 输入路径不在 `reports/`，已自动复制 | "原始文件不在 `reports/` 目录，已自动复制交付副本" |

**部分成功处理**：PDF 和 DOCX 至少一个成功时，导出命令返回 0（正常退出）。模型应告知用户哪个成功、哪个失败，以及失败的修复建议。

---

## 交付检查

导出完成后，确认以下文件：

| 文件 | 路径 | 说明 |
|------|------|------|
| 原始 Markdown | `reports/[主题].md` | 必须存在 |
| Rendered Markdown | `reports/[主题].rendered.md` | Mermaid 替换后的版本 |
| Mermaid 图片 | `reports/_assets/<报告文件名>/mermaid_*.png` | 按报告分目录，避免多报告互相覆盖 |
| PDF 调试 HTML | `reports/[主题].html` | PDF 导出的中间文件（可用于调试样式问题） |
| Word 文档 | `reports/[主题].docx` | Pandoc 或 python-docx 生成 |
| PDF 文档 | `reports/[主题].pdf` | Playwright 或 WeasyPrint 生成 |

> PDF 调试 HTML 文件会保留在 `reports/` 目录中。如果 PDF 样式有问题，可以直接在浏览器中打开此 HTML 检查排版。

---

## 故障排查指南

### Mermaid 图表未渲染

**现象 A**：输出显示 `[WARN] 检测到 Mermaid 图表，但未找到 mmdc`

**解决**：
```bash
npm install -g @mermaid-js/mermaid-cli
```

**现象 B**：`.rendered.md` 出现 `Could not find Chrome` 或 `图表 N 未渲染`

**原因**：`mmdc` 依赖 Puppeteer 的 Chromium；Cursor 沙箱曾把缓存指到临时目录，重启后浏览器丢失。

**智能体应**：
1. 直接重跑 `md_export.py`（脚本会自动使用 `workspace/.cache/puppeteer` 并尝试安装 Chromium）
2. 导出命令使用 `required_permissions: ["all"]`（需联网下载浏览器）
3. 勿把 Puppeteer 堆栈写入报告正文；失败时只保留简短说明 + mermaid 源码

**用户一次性手工修复**（仅当自动安装仍失败）：
```bash
npm install -g @mermaid-js/mermaid-cli
cd %APPDATA%\npm\node_modules\@mermaid-js\mermaid-cli
set PUPPETEER_CACHE_DIR=e:\Project\report-agent\workspace\.cache\puppeteer
npx puppeteer browsers install chrome@148.0.7778.97
```
安装后重新导出即可。不需要修改 Markdown 源文件。

### PDF 导出失败

**现象**：`[FAIL] PDF 导出失败`

**排查步骤**：

1. **先试 Playwright**（推荐）：
   ```bash
   pip install playwright
   python -m playwright install chromium
   ```
   Linux/Docker 环境还需系统依赖：
   ```bash
   python -m playwright install --with-deps chromium
   ```

2. **Playwright 不可用时试 WeasyPrint**：
   ```bash
   pip install weasyprint
   ```
   - Windows：WeasyPrint 需要 GTK，通常建议优先用 Playwright
   - Linux：可能需要 `sudo apt install libpango-1.0-0 libcairo2 libgdk-pixbuf2.0-0`

3. **中文乱码**：安装中文字体
   - Linux：`sudo apt install fonts-noto-cjk`
   - Windows/macOS：通常自带中文字体，无需额外安装

### Word 导出使用回退引擎

**现象**：`[WARN] Pandoc 不可用，DOCX 已使用 Python 回退`

**解决**：
- Windows：`winget install Pandoc.Pandoc` 或从 https://pandoc.org 下载
- Mac：`brew install pandoc`
- Linux：`sudo apt install pandoc`

Pandoc 生成的 Word 排版质量更高，支持自定义 `--reference-doc` 模板。python-docx 回退可以保证内容正确，但版式细节不如 Pandoc。

### 配色未生效

**现象**：PDF/DOCX 使用默认配色而非参考文档配色

**排查**：
1. 确认 `document-styles/styles.md` 存在且 `profile_status: generated`
2. 若 styles.md 有效但配色仍为默认，检查 `primary:` 和 `secondary:` 字段格式（应为 `#RRGGBB`）
3. 使用 `--ignore-styles` 参数可强制使用默认配色

---

## 导出设计原则

- `SKILL.md` 保留流程和调用入口，复杂逻辑在脚本中。
- 工具命名清楚：`md_export`（统一入口）、`internal/md_to_docx`、`internal/md_to_pdf`、`internal/_mermaid_preprocess`。
- Word 主路径优先 Pandoc，支持后续接入 `--reference-doc` 模板。
- Mermaid 必须先转图片，再交给 PDF / Word。
- 导出结果可检查：原始 Markdown、rendered Markdown、图片、PDF、Word 均在 `reports/` 下。
- PDF / DOCX 至少一个成功时退出码为 0。
