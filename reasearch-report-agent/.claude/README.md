# 报告智能体 (Report Agent)

一句话生成深度 Markdown 报告（自动导出 PDF/Word），或上传含占位符的 Word 模板生成填充后的 docx。

> 本目录即完整交付包，包含 `agents/`（流程编排）和 `skills/`（具体能力）。

## 目录结构

```
.claude/                           # 智能体配置包
├── README.md
├── agents/
│   └── research-report-agent.md            # 主编排：五阶段流程 + 模式分流（~220 行薄编排）
└── skills/
    ├── research-planner/          # 研究规划（Workflow Layer）
    ├── outline-generator/         # 大纲生成（Workflow Layer）
    ├── report-standards/          # 质量底线入口 + 篇幅专项规则（Policy Layer）
    │   ├── scripts/
    │   │   └── word_count.py
    │   ├── depth-rules.md
    │   ├── industry-profiles.yaml
    │   └── persona-profiles.yaml
    ├── document-export/           # Markdown 导出（Capability Layer）
    ├── document-styles/           # 文档画像提取（Capability Layer）
    ├── template-fill/             # Word 占位符填充（Capability Layer）
    └── kb-search/                 # 内部知识库检索（Capability Layer）

workspace/                         # 运行时工作区
├── state/                         # 运行时状态文件
│   ├── run-profile.yaml           # 本次报告专用画像（含 report_id）
│   ├── applied-style.yaml         # 本轮采用的参考文档约束
│   ├── slots.yaml                 # 模板填充槽位定义
│   └── <report_id>/               # 按报告隔离
│       ├── report-state.json      # 断点与进度
│       └── chapter-context.yaml   # 章节防重复（deep/ultra）
├── sources/[report_id]/
│   └── research_plan.yaml
├── outlines/
├── chapters/[report_id]/
├── exports/
│
├── .claude/                          # 智能体配置包
│   └── scripts/
│       └── state_manager.py          # 统一状态管理
│
reports/                               # 最终交付目录
```

## 依赖

```bash
pip install markdown playwright weasyprint python-docx pyyaml
python -m playwright install chromium
```

| 可选组件 | 用途 |
|---------|------|
| [Pandoc](https://pandoc.org/installing.html) | 高质量 Word 导出（推荐） |
| `@mermaid-js/mermaid-cli` | Mermaid 图表嵌入 PDF |
| `fonts-noto-cjk` 等中文字体 | Linux / Docker 中改善中文 PDF 显示 |

模板填充另需：`pip install python-docx pyyaml`（已含 python-docx）

## 快速开始

| 输入示例 | 说明 |
|---------|------|
| "分析中国新能源汽车市场" | Markdown + 自动 PDF + Word |
| 上传含 `{{字段}}` 的 docx + "按模板填充" | 填充后的 docx |

## Skill 三层模型

| 层 | Skill | 形态 | 职责 |
|----|-------|------|------|
| Workflow Layer | research-planner, outline-generator | 纯 Prompt | 规划：研究分解、大纲生成 |
| Capability Layer | kb-search, document-styles, document-export, template-fill | 有脚本 | 执行：检索、提取、导出、填充 |
| Policy Layer | report-standards | 规则+配置 | 约束：质量底线、反幻觉、档位 |

统一状态由 `.claude/scripts/state_manager.py` 管理，所有运行时状态持久化到 `workspace/state/`。

## 输出

| 模式 | 输出 |
|------|------|
| Markdown 报告 | `reports/[主题]_report_YYYYMMDD.md` |
| 自动导出 | 同前缀 `.pdf`、`.docx` |
| 模板填充 | `reports/[主题]_filled_YYYYMMDD.docx` |
| 槽位审计 | `reports/[主题]_slots_YYYYMMDD.yaml` |
