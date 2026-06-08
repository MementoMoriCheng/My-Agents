# 篇幅与深度规则

本文件负责报告深度档位、分章写作、超长报告任务包和字数校验。`SKILL.md` 只保留入口说明，具体执行规则以本文件为准。

## 篇幅与深度档位

档位参数集中定义于 [`depth-profiles.yaml`](depth-profiles.yaml)。阶段一选定档位后，全文结构、检索量、分章篇幅均按该文件执行。

| 档位 | 目标字数 | 一级章节 | 每章字数 | WebSearch 最少 | kb topK | 分章写入 |
|------|---------|---------|---------|---------------|---------|---------|
| 简报 brief | 3千–5千 | 4–6 | 300–500 | 6 | 3–5 | 否 |
| 标准 standard | 8千–1.5万 | 6–8 | 800–1500 | 10 | 5–8 | 否 |
| 深度 deep | 1.5万–2.5万 | 8–12 | 1500–2500 | 15 | 8–15 | 是 |
| **超长 ultra** | **4万–5.5万** | **12–18** | **2500–4000** | **25** | **15–20** | **是** |

**触发 ultra 的用户表述**：「5 万字」「万字报告」「超长深度」「完整行业报告」等（见 `depth-profiles.yaml` 的 `aliases`）。

**ultra 额外要求**：
- 每章至少 1 张数据表或 Mermaid 图
- 关键结论采用「数据 → 解读 → 含义/影响」三段式
- 阶段二结束后汇总检索结果生成 `workspace/sources/[report_id]/bibliography.yaml`
- 阶段三用户确认大纲后生成 `workspace/chapters/[report_id]/chapter_packs.yaml`（未确认前不得生成；见 research-report-agent「阶段三暂停规则」）
- 阶段四逐章写入时必须更新 `workspace/chapters/[report_id]/chapter_status.yaml`
- **禁止**因总字数多而建议拆分为多份子报告

文首元信息示例：

```markdown
> **报告深度**：超长版（目标 5 万字）
> **深度档位**：ultra
```

---

## 长报告写作路径（deep vs ultra）

> 解决「字数很多但不知道走哪条流程」的问题。两档**分章写入**，但严格程度不同；**禁止** deep 档位下一次写完全文，也**禁止**用自定义档位（如 `deep_extended`）绕过规则。

### 选型决策表

| 目标总字数 | 应选档位 | 阶段四写法 | 是否必须 chapter_packs | 是否必须 chapter_status |
|-----------|---------|-----------|----------------------|------------------------|
| ≤ 1.5 万 | standard | 可一次性全文 | 否 | 否 |
| 1.5 万–2.5 万 | **deep** | **逐章追加**（每次 1 个一级章） | **否** | **否** |
| ≥ 4 万 | **ultra** | 逐章 + 任务包 + 验收 | **是** | **是** |
| **2.5 万–4 万** | 须与用户确认 | 默认 **升级为 ultra**；若用户坚持 shorter，将目标压到 ≤2.5 万仍用 deep | 升级 ultra 则为是 | 升级 ultra 则为是 |

**2.5 万–4 万区间**：没有第三档位。不得新建 `deep_extended` 或在 deep 下把 `total_target_chars` 写到 3 万却走一次性全文。

### deep 路径（标准长报告）

适用：`depth` / `depth_profile` = `deep`，目标字数在 `depth-profiles.yaml` 的 `[15000, 25000]` 内。

**必须做：**

1. 阶段四按 `workspace/outlines/[report_id]_outline.yaml` **每次只写 1 个一级章节**，追加到 md（禁止覆盖前文）
2. 写作前 `state_manager init-context`；每章完成后更新 `workspace/state/[report_id]/chapter-context.yaml`
3. 每章引用 `bibliography.yaml` 中的 `[1]` 序号（yaml 内 `id` 为 REF001），遵守反幻觉规范

**不必做（ultra 才强制）：**

- `workspace/chapters/[report_id]/chapter_packs.yaml`
- `workspace/chapters/[report_id]/chapter_status.yaml`
- 章与章之间的 formal「验收通过」闸门（deep 以自检字数 + chapter-context 防重复为主）

**禁止：**

- 为省事**一次性生成** 8–12 章全文（即使用户说「直接做」，deep 仍须逐章追加）
- 总字数超过 2.5 万仍停留在 deep 档位

### ultra 路径（超长报告）

适用：`depth` = `ultra`，目标字数在 `[40000, 55000]`。

在 deep 路径全部「必须做」之上，**额外必须**：

1. 阶段三确认大纲后生成 `chapter_packs.yaml`（章数与大纲一致）
2. 阶段四每章写入后更新 `chapter_status.yaml`，**本章 `status: passed` 前不得写下一章**
3. 全文完成后按 `chapter_status` 定向扩写，轮次上限见 `depth-profiles.yaml` 的 `expand_rounds_if_below_target`

详见下文「超长报告分章控制」。

### 与历史运行的关系

若 `workspace/sources/<report_id>/` 与 state 里 `report_id` 不一致（旧任务遗留），新规则只约束**新创建**的 `state_manager create` 任务；迁移旧目录可选，不阻塞写作。

---

## 超长报告分章控制（ultra 适用）

ultra 报告不能只按总字数推进，必须按“分章任务包 → 章节验收 → 全文总检”执行。

### 章节任务包

阶段三用户确认大纲后，按已确认大纲 + 研究素材 + bibliography 生成
`workspace/chapters/[report_id]/chapter_packs.yaml`。每个一级章节必须有一个任务包：

```yaml
profile_status: generated
topic: [报告主题]
depth_profile: ultra
chapters:
  - id: ch01
    title: [章节名]
    target_chars: [2500, 4000]
    core_questions: []
    required_data_points: []
    required_tables_or_charts: []
    ref_ids: []
    min_ref_ids: 3
    required_case_or_standard: 1
    avoid_repeating: []
    writing_notes: []
```

有效条件：

- `profile_status: generated`
- `depth_profile: ultra`
- `chapters` 数量与已确认大纲的一级章节一致
- 每章至少包含 1 个 `core_questions` 条目和至少 1 个 `ref_ids`（引用自 bibliography.yaml）
- 每章 `min_ref_ids` 默认 **3**（policy_argumentation 不得下调）
- 每章 `required_case_or_standard` 默认 **1**（至少 1 个公开案例或标准锚点）
- 每章至少规划 1 个数据表或 Mermaid 图，若数据不足需写明“数据待补充”

### 章节验收状态

阶段四逐章写入时，每完成一个一级章节，就更新 `workspace/chapters/[report_id]/chapter_status.yaml`：

```yaml
profile_status: generated
topic: [报告主题]
depth_profile: ultra
chapters:
  - id: ch01
    title: [章节名]
    status: passed
    actual_chars: 3200
    source_count: 5
    tables_or_charts_count: 1
    has_data_interpretation_impact: true
    repetition_risk: low
    issues: []
```

本章通过条件：

- `actual_chars` 达到 `depth-profiles.yaml` 中 ultra 的 `section_chars` 下限
- `source_count` 不为 0，且关键数据已标注来源
- `tables_or_charts_count` 至少为 1
- 至少有一处「数据 → 解读 → 含义/影响」三段式分析
- `issues` 为空，或只包含不影响交付的轻微问题

若本章不通过，不得进入下一章；必须先按 `issues` 定向扩写或补充说明。数据确实缺失时，允许通过，但必须在 `issues` 中记录缺口，并在正文标注「数据待补充」。

### 全文总检

所有章节完成后，再运行 `word_count.py`。若总字数不足，优先根据 `chapter_status.yaml` 中 `actual_chars` 最低、`issues` 最多的 2–3 章扩写。ultra 最多执行 `depth-profiles.yaml` 中 `expand_rounds_if_below_target` 配置的轮次数，仍不足时保留已完成报告并说明不足原因，不编造内容凑字数。

---

## 分章扩写手法（deep / ultra 适用）

单章字数不足时，优先用以下手法**加深分析**（非空洞重复）：

| 手法 | 说明 |
|------|------|
| 历史对比 | 近 3–5 年关键指标纵向对比 + 驱动因素 |
| 区域拆分 | 国内分区域 / 全球分市场，各配数据表 |
| 竞品矩阵 | 3–5 家头部企业多维对比表 + 差异化解读 |
| 政策时间线 | 近 3 年重大政策节点及行业影响 |
| 产业链拆解 | 上中下游各环节规模、毛利、集中度 |
| 情景分析 | 乐观/基准/悲观三种假设及触发条件 |
| 案例深描 | 1–2 个代表性企业或产品的详细剖析 |
| 机制对照 | policy 报告：具名制度机制与政策条文对照表 |
| 标准锚点 | 引用 GJB/法规原文条款与制度设计映射 |

数据不足时标注「数据待补充」，**不编造**凑字数。

---

## 交付质量校验（deep / ultra 适用）

阶段四末尾、阶段五前，在 `word_count.py` 之后**必须**运行：

```bash
python skills/report-standards/scripts/delivery_checks.py ../reports/xxx.md --report-id <report_id> --profile [deep|ultra]
```

退出码非 0 时禁止 `transition --status done`。检查项见脚本说明及 `policy-research-rules.md`。

---

## 字数校验

阶段四末尾、阶段五前可运行：

```bash
# （在 .claude 目录下执行）
python skills/report-standards/scripts/word_count.py ../reports/主题_report_YYYYMMDD.md --profile ultra
python skills/report-standards/scripts/word_count.py ../reports/xxx.md --target 50000
```

退出码 2 表示未达目标，需对 `short_chapters` 列表中的章节定向扩写。ultra 模式下应同时参考 `chapter_status.yaml`，优先扩写最短且问题最多的章节。
