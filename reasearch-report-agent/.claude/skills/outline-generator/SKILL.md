---
name: outline-generator
description: 报告大纲生成技能。基于研究摘要、运行画像和深度档位，生成结构化的多级报告大纲，确保章节逻辑完整、覆盖全面，每章映射对应研究任务。当用户确认研究计划后需要生成报告目录结构、或在 research-report-agent 阶段二完成进入阶段三时，必须使用本技能。模板填充模式下改为生成槽位研究映射而非章节大纲。
---

# 报告大纲生成 (Outline Generator)

> Workflow Layer 的规划型 Skill。只做大纲生成，不撰写正文。
> 依赖 research-planner 输出的研究计划 + kb-search 的检索结果作为输入。

## 职责边界

本 skill 负责将研究结果、运行画像和深度档位转化为结构化的报告大纲。它**不执行研究**（由 research-planner + kb-search 执行），**不撰写正文**（由 research-report-agent 阶段四执行）。

**输入**：
- 研究摘要（来自 `workspace/sources/[report_id]/kb_results/` 聚合）
- `research_plan.yaml`（来自 research-planner）
- `run-profile.yaml`（来自 research-report-agent 阶段一）
- `depth-profiles.yaml`（章节数与字数参数，以 `report-standards/depth-profiles.yaml` 为准）
- `bibliography.yaml`（来自阶段二末尾汇总，提供引用编号和评级；若尚未生成则 ref_ids 暂空）
- `applied-style.yaml`（文档画像模式下来自 `workspace/state/applied-style.yaml`）
- 模板填充模式下：`workspace/state/slots.yaml`（替代章节大纲，生成槽位研究映射）

**输出**：
- 自由撰写/文档画像模式：`workspace/outlines/[report_id]_outline.yaml` + 用户可读的 Markdown 大纲
- 模板填充模式：`workspace/outlines/[report_id]_slot_map.yaml`（槽位→研究任务映射，不生成章节大纲）

**persona 差异处理**：大纲层负责章节优先级排序和取舍；写作层（阶段四）负责语气、措辞和建议方式。本 skill 决定"写哪些章节、每章多长"，阶段四决定"怎么写"。

---

## 大纲生成规则

### 1. 深度参数以 depth-profiles.yaml 为准

所有深度相关参数（目标字数、章节数、每章字数）以 `report-standards/depth-profiles.yaml` 为准，本 skill 不自行维护参数表。

**档位字段约束**：`_outline.yaml` 的 `depth` 只能是 `brief` / `standard` / `deep` / `ultra`，必须与 `workspace/state/<report_id>/report-state.json` 的 `depth` 及 `run-profile.yaml` 的 `depth_profile` 一致。禁止 `deep_extended` 等自定义值；`total_target_chars` 从对应档位的 `target_chars` 读取。

| 档位 | 一级章节数 | 每章二级小节 | 目标字数/章 |
|------|-----------|-------------|------------|
| brief | 4–6 | 1–2 | 300–500 |
| standard | 6–8 | 2–3 | 800–1,500 |
| deep | 8–12 | 2–4 | 1,500–2,500 |
| ultra | **12–18** | **2–4** | **2,500–4,000** |

### 2. 通用章节骨架与按深度选择规则

以下为完整的 14 章骨架。每个档位按规则从中选取。

| # | 通用章节 | 最低档位要求 | 说明 |
|---|------|-------------|------|
| 1 | 执行摘要 | brief | 核心结论、关键数据、决策要点 |
| 2 | 行业定义与分类 | standard | 行业边界、分类标准、产业链定位 |
| 3 | 行业全景 | ultra | 行业概览、发展阶段、生命周期 |
| 4 | 市场规模 | brief | 全球/中国、历史/预测、区域/赛道拆分 |
| 5 | 产业链分析 | deep | 上中下游各环节规模、毛利、集中度 |
| 6 | 竞争格局 | standard | 市场份额、主要玩家、进入壁垒 |
| 7 | 技术/商业模式 | deep | 关键技术路线、商业模式创新 |
| 8 | 政策与监管 | standard | 核心政策、监管趋势、合规要求 |
| 9 | 区域分析 | ultra | 主要区域市场对比、区域特色 |
| 10 | 企业案例 | deep | 2–5 家代表性企业深度分析 |
| 11 | 投融资分析 | ultra | 融资事件、热门赛道、资本偏好 |
| 12 | 风险与挑战 | standard | 行业风险、不确定性、关键假设 |
| 13 | 展望与建议 | brief | 趋势预测、策略建议、投资/行动方向 |
| 14 | 附录 | ultra | 数据来源、方法论、术语表 |

**各档位选取规则**：

**brief（4-6 章）**：
- 必选（3 章）：执行摘要、市场规模、展望与建议
- 从 standard+ 池（行业定义、竞争格局、政策监管、风险与挑战）中选 1-3 章，选择优先级：
  1. 行业画像的 `focus_sections` 命中的章节优先
  2. 用户身份画像的 `decision_focus` 命中的章节次之
  3. 若仍不足，按以下默认顺序选取：竞争格局 → 风险与挑战 → 政策与监管 → 行业定义

**standard（6-8 章）**：
- 必选（7 章）：执行摘要、行业定义与分类、市场规模、竞争格局、政策与监管、风险与挑战、展望与建议
- 可选（0-1 章）：从 deep+/ultra 池中按行业画像选择一个最相关的章节（如 manufacturing → 产业链分析，internet → 技术/商业模式，healthcare → 企业案例）

**deep（8-12 章）**：
- 必选（10 章）：standard 的 7 章 + 产业链分析、技术/商业模式、企业案例
- 可选（0-2 章）：从 ultra 池中按行业画像和用户身份选择（如 investor → 投融资分析，government → 区域分析，researcher → 附录）

**ultra（12-18 章）**：
- 全部 14 章 + 拆分扩展（见下方 ultra 拆分规则）

### 3. 按行业画像调整章节

以下为每个行业的章节调整操作。调整后章节总数仍须在深度档位的章节数范围内。

| industry_profile | 操作 |
|-----------------|------|
| **healthcare/biopharma** | ① 新增一级章节「管线与临床进展」（从技术/商业模式中独立），target_chars 占技术/商业模式原目标的 60%；② 技术/商业模式更名为「技术平台与研发模式」，target_chars 下调 30%，侧重技术平台而非管线；③ 竞争格局中增加「已上市竞品对比」二级小节 |
| **finance** | ① 新增一级章节「监管与合规框架」（从政策与监管中独立），target_chars 上浮 40%；② 弱化产业链分析：降为二级，合并到行业定义与分类下，target_chars 下调 50%，改为「行业结构与参与主体」；③ 风险与挑战中增加「压力测试与尾部风险」二级小节 |
| **consumer** | ① 新增一级章节「消费人群与渠道分析」（从竞争格局中独立），含用户画像、渠道结构、品牌心智；② 市场规模中增加「价格带与消费分层」二级小节；③ 弱化技术/商业模式：target_chars 下调 30%，改为「渠道与营销模式」 |
| **manufacturing** | ① 产业链分析拆为两个一级章节：「上游供应链分析」+「中游制造与下游应用」，target_chars 各分原目标 50%；② 新增「产能与成本结构」一级章节（从市场规模中拆分）；③ 弱化投融资分析：降为二级并合并到竞争格局下 |
| **energy** | ① 新增一级章节「政策驱动与碳约束」（从政策与监管中独立）；② 市场规模中增加「装机与消纳」二级小节；③ 技术/商业模式更名为「技术路线与经济性」，增加 LCOE 对比内容；④ 弱化企业案例：只保留 1-2 家代表性项目 |
| **internet/tech** | ① 新增一级章节「用户规模与生态分析」（从市场规模中独立），含 MAU/DAU、用户画像、生态版图；② 技术/商业模式拆为两个一级章节：「技术架构演进」+「商业模式与变现效率」；③ 弱化产业链分析：降为二级合并到行业定义下，侧重平台生态而非传统产业链 |
| **policy** | ① 新增一级章节「政策文件与规划目标」（从政策与监管中独立）；② 新增「财政投入与地方试点」一级章节；③ 弱化技术/商业模式和投融资分析：合并为一章「产业支撑与资本环境」，target_chars 下调 40% |
| **defense_software** | ① **不使用**商业 14 章骨架；采用 policy 骨架（绪论→现状→矛盾→四专题→缺口集成→结论）；② 用户指定提纲时严格遵循用户一级/二级标题；③ 每章标注 `ref_ids` 与机制设计类 `core_questions` |

### 3.1 policy_argumentation 专用骨架

当 `run-profile.yaml` 的 `report_type: policy_argumentation` 时：

- **忽略**商业报告 14 章骨架（执行摘要、市场规模、竞争格局等），除非用户明确要求
- **默认骨架**（用户未指定提纲时）：

| # | 章节 | 说明 |
|---|------|------|
| 1 | 绪论 | 背景、目的、范围、概念 |
| 2 | 现状与趋势 | 态势、政策环境、实践、趋势 |
| 3 | 矛盾问题分析 | 多维矛盾与深层成因 |
| 4–7 | 分专题制度机制 | 研发管理 / 敏捷计价 / 建设模式 / 业务运用（可合并或拆分视 ultra 字数） |
| 8 | 政策制度缺口与体系化优化 | 缺口识别、重构思路、清单、实施路径 |
| 9 | 结论与展望 | 结论、创新点、后续研究 |

- ultra 可将第 4–7 章拆为独立一级章，使总章数达 12–18
- 大纲 Markdown 须标注 `report_type: policy_argumentation`

---

> "强化"操作 = target_chars 上浮 20-40%、从二级升为一级、新增独立章节。"弱化"操作 = target_chars 下调 30-50%、降为二级合并到相关章节、减少小节数量。新增/拆分章节时，从骨架中合并弱化掉的章节以保持总数在深度档位范围内。

**跨行业主题**：主题涉及多个行业时，合并各行业的操作列表，冲突时按主题侧重排序——靠前的行业操作优先执行。

### 4. 按用户身份调整章节优先级

用户身份来自 `run-profile.yaml` 的 `selected_profiles.persona_profile`，影响章节取舍和顺序：

| persona_profile | 优先提升的章节 | 可降级/合并的章节 | 说明 |
|-----------------|--------------|------------------|------|
| **investor** | 投融资分析（ultra→deep+可用）、竞争格局（顺序提前至第 2）、风险与挑战（增加退出和估值风险小节） | 附录（可省略）、政策与监管（合并到风险中） | 先给投资判断，再展开论证 |
| **executive** | 竞争格局（顺序提前）、展望与建议（拆为"战略选择"+"行动路径"两个一级章） | 行业定义与分类（压缩为一段放入执行摘要）、附录（省略） | 结论先行，强调取舍和路径 |
| **government** | 政策与监管（拆为一整章）、区域分析（ultra→deep+可用）、产业链分析（侧重招商价值） | 投融资分析（降为二级，侧重产业资本而非 VC）、企业案例（侧重落地项目而非商业成功） | 强调政策匹配和产业带动 |
| **researcher** | 附录（ultra→deep+可用，含方法论、假设、口径说明）、风险与挑战（增加情景分析小节） | 执行摘要（压缩而非删除） | 强调可复核和不确定性 |
| **sales_marketing** | 竞争格局（增加竞品对比矩阵）、企业案例（侧重客户场景和卖点） | 投融资分析（可省略）、附录（可省略） | 输出面向客户的内容 |
| **product_manager** | 技术/商业模式（拆为技术+产品两层）、竞争格局（增加功能矩阵）、企业案例（侧重产品差异） | 投融资分析（可省略）、区域分析（合并到市场规模） | 输出产品机会和优先级 |
| **general_business** | 无特殊调整 | 无特殊调整 | 使用行业画像默认骨架 |

> persona 调整叠加在行业调整之上。行业调整决定了"有哪些章节"，persona 调整决定了"哪些章节更重要"。两者冲突时，persona 的优先级/顺序调整优先，行业的章节增删优先。

### 5. 每章必须映射研究任务

大纲中每章必须关联 `research_plan.yaml` 中的 1 个或多个 `task.id`，确保：
- 所有 `critical` 和 `high` 优先级的任务至少被一个章节覆盖
- `medium` 优先级任务在章节数有限时可被合并到相关章节
- 章节不凭空产生无数据支撑的内容
- 检索素材能被有效分配到对应章节

**data_insufficient 标记**：当某章节所需的研究素材不足（对应的 research task 检索结果为空或仅 C/D 级来源），该章节的 `research_tasks_mapped` 中对应 task 标注为 `data_insufficient`：

```yaml
research_tasks_mapped:
  - task_id: "task_01"
    status: "covered"
  - task_id: "task_04"
    status: "data_insufficient"
    note: "技术路线数据仅找到 C 级来源，建议用行业报告补充"
```

### 6. ultra 章节顺序建议

```
执行摘要 → 行业定义与分类 → 行业全景 → 市场规模(全球) →
市场规模(中国) → 产业链分析(上游) → 产业链分析(中游) →
产业链分析(下游) → 竞争格局 → 技术路线 → 政策监管 →
区域分析 → 企业案例研究 → 投融资分析 → 风险与挑战 →
展望与趋势 → 策略建议 → 附录
```

> 以上顺序可按行业画像和用户身份调整优先级后重排。

### 7. 模板填充模式特殊规则

当 `workspace/state/slots.yaml` 存在且非空时（即 Agent 处于 template-fill 模式）：

- **不生成章节大纲**：文档结构由 docx 模板固定
- 改为生成 `workspace/outlines/[report_id]_slot_map.yaml`，将每个 slot 映射到 research_plan.yaml 中的 task
- slot_map 格式见下方输出格式章节
- 若 slots.yaml 和 applied-style.yaml 同时存在，以 slots.yaml 为准

### 8. 文档画像模式特殊规则

当 `workspace/state/applied-style.yaml` 存在且 `profile_status: generated` 时：
- 一级章节**先对齐** `structure_constraints.outline`
- 在继承结构的基础上补充行业/身份画像需要的章节
- 调整处需在 Markdown 大纲中注明原因（格式：`> 调整原因：...`）
- 若 applied-style.yaml 的 outline 为空或无效 → 回退到行业推断，不得直接套用旧 styles.md

---

## 输出格式

### 自由撰写/文档画像模式：_outline.yaml

```yaml
# workspace/outlines/[report_id]_outline.yaml
report_id: "20260601_ai_agent"
generated_at: "2026-06-01T12:00:00"
depth: "standard"
total_target_chars: [8000, 15000]
structure_source: "行业推断"  # 行业推断 / 参考文档 / 混合

industry_profile: "internet"
persona_profile: "investor"
writing_viewpoint: "投资判断"

# bibliography 已生成时为 true，否则为 false
bibliography_available: true

chapters:
  - id: "ch01"
    title: "执行摘要"
    level: 1
    target_chars: [800, 1500]
    subsections:
      - id: "ch01.1"
        title: "研究范围与方法"
        level: 2
      - id: "ch01.2"
        title: "核心结论"
        level: 2
    research_tasks_mapped:
      - task_id: "task_01"
        status: "covered"
    ref_ids:
      - "REF001"
      - "REF003"

  - id: "ch02"
    title: "行业定义与分类"
    level: 1
    target_chars: [800, 1500]
    subsections:
      - id: "ch02.1"
        title: "AI Agent定义与核心特征"
        level: 2
      - id: "ch02.2"
        title: "行业分类体系"
        level: 2
    research_tasks_mapped:
      - task_id: "task_01"
        status: "covered"
      - task_id: "task_04"
        status: "data_insufficient"
        note: "技术分类标准数据不足，建议追加技术标准相关检索"
    ref_ids:
      - "REF001"
      - "REF004"

  - id: "ch03"
    title: "市场规模分析"
    level: 1
    target_chars: [1200, 2000]
    subsections:
      - id: "ch03.1"
        title: "全球市场总体规模"
        level: 2
      - id: "ch03.2"
        title: "中国市场规模与增速"
        level: 2
      - id: "ch03.3"
        title: "增长驱动因素"
        level: 2
    research_tasks_mapped:
      - task_id: "task_02"
        status: "covered"
    ref_ids:
      - "REF002"
      - "REF005"

  # standard 模式共 7-8 章，以上为前 3 章示例

# bibliography 未生成时，所有 ref_ids 为空数组，
# 大纲状态标记为 draft，在生成的 Markdown 中注明"待阶段二完成补充引用"
```

> 上例为 standard 档（7-8 章），仅展示前 3 章以说明字段结构。

### 模板填充模式：_slot_map.yaml

```yaml
# workspace/outlines/[report_id]_slot_map.yaml
report_id: "20260601_ai_agent"
generated_at: "2026-06-01T12:00:00"
mode: "template_fill"
template_source: "workspace/templates/xxx.docx"

slot_mappings:
  - slot_id: "{{市场规模}}"
    slot_label: "市场规模分析"
    research_tasks: ["task_02"]
    data_requirements:
      - "全球市场规模 2022-2026"
      - "中国市场规模 2022-2026"
      - "增速与预测"
    ref_ids: ["REF002"]

  - slot_id: "{{竞争格局}}"
    slot_label: "竞争格局分析"
    research_tasks: ["task_03", "task_05"]
    data_requirements:
      - "主要玩家市场份额"
      - "进入壁垒分析"
    ref_ids: ["REF003"]
```

### Markdown 版本（供用户确认）

```markdown
## 报告大纲（请确认）

**结构来源**：行业推断
**行业画像**：互联网/TMT
**用户身份画像**：投资人
**写作视角**：投资判断
**深度档位**：standard
**目标总字数**：8,000–15,000
**参考来源状态**：bibliography 已生成 / 待补充

| # | 章节 | 目标字数 | 引用数 | 二级小节 | 数据状态 |
|---|------|---------|-------|---------|---------|
| 1 | 执行摘要 | 800–1500 | 2 | 研究范围与方法 / 核心结论 | 充足 |
| 2 | 行业定义与分类 | 800–1500 | 2 | AI Agent定义 / 分类体系 | 部分不足 |
| 3 | 市场规模分析 | 1200–2000 | 2 | 全球市场 / 中国市场 / 增长驱动 | 充足 |
| … | … | … | … | … | … |

> 行业调整：新增「用户规模与生态分析」章节（internet 行业专项），合并产业链分析到行业定义下
> 身份调整：竞争格局顺序提前至第 2 位（investor 视角）
```

---

## 保存与调用

1. 确保目录存在：`workspace/outlines/`
2. 自由撰写/文档画像模式：生成 `workspace/outlines/[report_id]_outline.yaml`
3. 模板填充模式：生成 `workspace/outlines/[report_id]_slot_map.yaml`
4. 同时生成 Markdown 版本展示给用户确认
5. **暂停**：完成步骤 4 后**必须结束当轮**，不得与步骤 6 同轮执行
6. 用户确认后执行：`python .claude/scripts/state_manager.py outline-confirmed --report-id [report_id]`

**阶段三暂停（与 research-report-agent 一致）**

- 展示「## 报告大纲（请确认）」后停止，等待用户「确认 / 继续 / 修改…」
- 禁止同轮：`outline-confirmed`、写 `reports/*.md`、ultra 的 `chapter_packs.yaml`
- `report-state.json` 中 `skip_outline_confirm: true`（阶段一 `create --skip-outline-confirm`）时：仍须生成 `*_outline.yaml`，可只发简要摘要并自动执行步骤 6

---

## 容错

| 场景 | 处理方式 |
|------|---------|
| 研究素材不足 | 对应 task 标记为 `data_insufficient`，在 note 中写明缺失内容和建议补充渠道 |
| bibliography.yaml 不存在 | ref_ids 全部置空，大纲标记为 draft；Markdown 中注明"待阶段二完成后补充引用" |
| applied-style.yaml 无效 | 回退到行业推断，在 Markdown 大纲中注明"参考文档结构不可用，已回退行业推断" |
| ultra 模式章节数不足 12 | 从 ultra 独有章节（行业全景、区域分析、投融资分析、附录）中补足，素材不足时合并相关维度而非直接减少章节数 |
| 行业画像未命中（generic） | 只使用通用骨架，不做行业专项调整；按通用 focus_sections 选择章节 |
| persona 未命中（generic） | 使用 general_business 默认值，不做 persona 调整 |
| 模板填充模式下 slots.yaml 为空 | 回退到自由撰写模式生成章节大纲，并在 Markdown 中注明原因 |
| 跨行业主题 | 合并多个行业的章节调整操作，冲突时按主题侧重排序，在 Markdown 中注明"跨行业合并：行业 A + 行业 B" |
| brief 档选择章节不足 4 | 从 standard+ 池中按默认顺序补充：竞争格局 → 风险与挑战 → 政策与监管 → 行业定义 |
