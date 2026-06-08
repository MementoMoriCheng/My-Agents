---
name: document-styles
description: 从用户上传的 docx/pdf 参考文档提取文档画像（结构、文风、呈现习惯、视觉样式），写入 styles.md。当用户要求"按此格式"/"参照此模板"/"风格一致"时使用。
---

# 文档画像提取

当用户上传文档（.docx/.pdf）并要求「按此格式」「参照此模板」「风格一致」时，**先执行此 skill 提取文档画像，再进入报告撰写流程**。

参考文档提供「怎么写、怎么排」；行业推断提供「写什么重点」。本 skill 负责前者。

## 职责边界

本 skill 只负责提取参考文档的结构、文风、呈现习惯和视觉线索，不负责事实采集，也不直接生成最终报告。报告事实、数据来源和反幻觉规则仍由 `kb-search` 与 `report-standards` 共同约束。

## 依赖

```bash
pip install python-docx pyyaml pdfplumber pypdf
```

## 自动提取工作流

提取分为两步：先运行脚本提取机器可读字段，再由 AI 补充主观判断。

### 步骤 1：运行 extract_styles.py

```bash
# .docx（推荐带 report_id，同时生成 Pandoc reference-doc）
python skills/document-styles/scripts/extract_styles.py <path/to/reference.docx> --report-id [report_id]

# .pdf
python skills/document-styles/scripts/extract_styles.py <path/to/reference.pdf>

# 自定义输出路径
python skills/document-styles/scripts/extract_styles.py <path/to/reference.docx> --output skills/document-styles/styles.md

# 查看详细日志
python skills/document-styles/scripts/extract_styles.py <path/to/reference.docx> --verbose
```

脚本自动提取以下字段到 `styles.md`：

| 类别 | 自动提取 | 说明 |
|------|---------|------|
| visual | 字体名称/大小/粗斜体、页边距、主题色 | 配色仅 .docx 支持 |
| structure | H1/H2 序列、是否含摘要/附录/目录 | 标题靠样式识别（docx）或启发式（pdf） |
| tone | 句数、平均句长、句长分布、段落统计 | 分布为 short/medium/long 百分比 |
| presentation | 表格数量/行列/合并单元格、列表数量、图片数量 | PDF 表格检测为启发式 |
| metadata | 匹配「编制单位」「数据截止」「密级」等字段 | 通过正则从文首扫描 |
| industry | 行业关键词匹配（新能源/医疗/金融/科技…） | 仅匹配，不推断 |

### 步骤 2：检查提取结果

打开 `styles.md` 查看 `extraction_warnings` 列表。常见情况：

- **profile_status: empty** — 文档无有效文本（空文档、扫描件），需跳转到「无文档上传时」处理
- **PDF 标题检测未产生有效大纲** — PDF 可能缺少标准标题样式，需人工补充结构
- **visual.fonts 缺失** — 非标准字体或 PDF 字体信息不可用

> .docx 中字体配色（primary/secondary）从文档主题色提取。若提取为空，导出时使用默认颜色。

### 步骤 3：AI 填充主观判断字段

脚本无法处理以下分类型判断。打开 `styles.md`，在相应位置填入您的分析：

#### 叙述风格判断（填入 `tone.ai_judgment`）

脚本提供了 `sentence_length_distribution`（短/中/长句比例），您需要：

- **结论先行**：文档是否多数段落首句即为段落结论？`true` / `false`
- **术语密度**：`high`（行业黑话密集）/ `medium` / `low`（面向非专业读者）
- **语态倾向**：`active`（主动）/ `passive`（被动）/ `mixed`

判断依据：通读 3-5 段正文，观察句子模式和用词。若不确定，取 `medium`。

#### 行业推断（填入 `industry_signals.ai_judgment`）

脚本仅匹配关键词，无法确定文档的实际行业归属。判断：

- **行业分类**：从检测到的高分行业中选择 1-2 个最准确的
- **报告类型**：市场分析 / 企业研究 / 竞品对比 / 趋势研判 / 政策解读
- **写作视角**：投资人 / 高管 / 政府 / 从业者 / 学者 / 媒体 / 咨询师

#### 图表偏好（填入 `presentation.preferred_chart_types`）

从文档中实际出现的图表推断：`trend`（趋势图）/ `flow`（流程图）/ `pie`（占比图）/ `bar`（柱状图）/ `table`（表格为主）

### 步骤 4：生成应用约束

```bash
# 默认输出 workspace/state/applied-style.yaml
python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md

# 自定义输出路径
python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md -o ../workspace/state/applied-style.yaml

# 仅查看摘要，不写入
python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md --summary
```

脚本将 `styles.md` 中的原始画像转换为**应用约束**，并自动推断：

- `sentence_length`：根据分布比例取 dominant 分类
- `table_density`：根据表格/章节比计算 low/medium/high
- `list_usage`：根据列表/句子比计算

转换后的约束写入 `workspace/state/applied-style.yaml`，**AI 仍需填充**：

- `tone_constraints.conclusion_first` — 结论先行判断
- `tone_constraints.terminology_density` — 术语密度
- `presentation_constraints.preferred_chart_types` — 图表偏好

## 边缘情况处理

| 场景 | 处理方式 |
|------|---------|
| **扫描版 PDF（无文本层）** | 脚本检测到每页 < 10 字符时，设 `profile_status: empty` 并给出警告。此时跳过自动提取，直接使用 report-standards 的默认骨架；或先用 OCR 预处理 PDF |
| **密码保护** | 脚本报错退出。请用户先解密文档再运行 |
| **空文档** | 脚本设 `profile_status: empty` 并标记警告 |
| **无标题样式的 .docx** | 脚本回退检测数字编号段落（一、/1./第X章），但精度有限，需检查补充 |
| **超大文档（>200 页）** | 脚本限制提取前 200 页，结果中设 `extraction_truncated: true` |
| **非标准字体** | 脚本记录字体名称但不阻塞，导出时回退默认字体 |

## 无文档上传时

跳过此 skill，结构由 `skills/report-standards/SKILL.md` 中的行业适配指引或默认骨架决定，并且不得读取或沿用旧的 `styles.md` 或 `workspace/state/applied-style.yaml`。

---

## 融合应用规则（撰写阶段遵守）

冲突时优先级：**参考文档画像 > 行业推断 > 默认模板**。

### 必须继承

- 参考文档的**一级章节顺序与命名风格**（可同义替换，不可无故删改）
- 文首元信息块的字段类型（如「数据截止」「编制单位」）
- 叙述风格倾向（句长、结论先行习惯）

### 灵活调整

- 二级以下子节按本次采集数据增删；**无数据的章节不硬凑**
- 章节名可因行业术语替换（如「竞争格局」→「管线与临床进展」），但保持同级逻辑
- 表格/图表数量随数据丰富度浮动，不机械复制参考文档的图表密度

### 允许覆盖

当参考文档结构明显不适配当前主题（如政策解读模板用于企业财报）：
- **保留**文风、元信息块格式、呈现习惯
- **重组**章节结构，按主题与行业推断调整
- 在文首注明：`结构已按主题调整，文风继承自参考文档`

### 禁止机械复制

- 不照搬参考文档中的过时数据、具体公司名
- 不继承参考文档中的旧结论、旧时间范围或与本次主题无关的判断
- 不保留与当前主题无关的章节
- 不因参考文档缺少某模块而省略 report-standards 要求的数据来源表

## 撰写时应用

若本轮处于文档画像模式，且 `styles.md` 包含 `profile_status: generated` 与有效 `document_profile`：

1. **运行脚本**：`extract_styles.py --report-id [report_id]` → `styles.md`（自动提取）
2. **（仅 .docx）**：同一步生成 `workspace/state/[report_id]/pandoc-reference.docx`，供 `document-export` 的 Pandoc `--reference-doc` 使用
3. **AI 补充**：在 `styles.md` 中填写主观判断字段
4. **生成约束**：`convert_to_constraints.py` → `workspace/state/applied-style.yaml`（含 `export_constraints.pandoc_reference_docx`）
5. **AI 补充约束**：在 `applied-style.yaml` 中填充 `conclusion_first`、`terminology_density`、`preferred_chart_types`
6. **结构**：以 `applied-style.yaml` 的 `structure_constraints.outline` 为主骨架
7. **文风**：对齐 `tone_constraints` 与 `presentation_constraints`
8. **元信息**：保留 `metadata_constraints.required_blocks` 中的字段类型
9. **Word 版式**：阶段五 `md_export.py` 自动加载 reference-doc（需 Pandoc）；无 Pandoc 时回退 python-docx 统一字体，无法完全还原参考样式

阶段三输出大纲前必须读取 `applied-style.yaml`，并在大纲中列出「继承自参考文档的章节」与「按主题新增/调整的章节」。阶段四生成正文时，每章都要遵守该文件中的文风、表格和列表约束。

自由撰写模式下即使 `styles.md` 或 `applied-style.yaml` 存在，也必须忽略。
