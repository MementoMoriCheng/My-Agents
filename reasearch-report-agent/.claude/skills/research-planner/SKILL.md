---
name: research-planner
description: 研究规划技能。将用户报告主题拆解为结构化的研究任务列表，每个任务附带具体搜索查询建议，确保检索覆盖关键维度。当用户提到"研究计划"、"研究任务"、"搜索规划"、报告前期准备，或在 research-report-agent 阶段一完成、需要为 kb-search 和 WebSearch 生成检索路线图时，必须使用本技能。Workflow Layer — 纯 Prompt，无 Python 脚本。
---

# 研究规划 (Research Planner)

> Workflow Layer 的规划型 Skill。只做研究任务分解，不执行搜索。
> 依赖 Capability Layer 的 `kb-search` 和 WebSearch 按任务执行检索。

## 职责边界

本 skill 负责将用户报告主题转化为结构化的研究计划。它**不执行搜索**（由 kb-search 和 WebSearch 执行），**不生成报告大纲**（由 outline-generator 执行），**不撰写正文**（由 research-report-agent 阶段四执行）。

**输入**：
- 报告主题（来自 research-report-agent 阶段一）
- 深度档位（brief / standard / deep / ultra，参数见 `report-standards/depth-profiles.yaml`）
- 行业画像（来自 run-profile.yaml 的 `selected_profiles.industry_profile`）
- 写作视角（来自 run-profile.yaml 的 `writing_viewpoint`）
- 关键关注点（来自 run-profile.yaml 的 `focus_sections` / `key_metrics`）

**输出**：`workspace/sources/[report_id]/research_plan.yaml`（`report_id` 必须来自 `state_manager create`，禁止自行编造）

---

## 研究任务分解规则

### 1. 按深度档位确定任务数量

| 档位 | 研究任务数 | 覆盖维度 |
|------|-----------|---------|
| brief | 6 | 仅六大核心维度，行业专项维度合并到对应核心维度中 |
| standard | 8 | 六大维度 + 2 个按行业画像补充的专项 |
| deep | 12 | 六大维度 + 产业链拆分 + 技术/商业模式 + 区域/赛道 + 企业案例 |
| ultra | **18** | 六大维度全拆为子任务 + 产业链各环节独立任务 + 区域拆分 + 多技术路线 + 多企业深描 + 情景分析 |

> 字数、章节数等深度参数以 `report-standards/depth-profiles.yaml` 为准，本 skill 只决定研究任务层面。

### 1.1 report_type 分流

读取 `run-profile.yaml` 的 `report_type`：

- **`industry_research`（默认）**：使用下文「六大核心维度」
- **`policy_argumentation`**：使用「政策研究核心维度」（见 2.1 节），**不得**生成市场规模/竞争格局/投融资等商业维度任务（除非用户明确要求）

---

### 2. 六大核心维度（industry_research 必须覆盖）

| # | 维度 | core_question 模板 |
|---|------|-------------------|
| 1 | 行业定义与范围 | 该行业的边界如何界定？主流分类标准是什么？产业链各环节如何划分？ |
| 2 | 市场规模 | 全球及中国市场规模有多大？历史增速和未来预测如何？区域分布有何特征？ |
| 3 | 竞争格局 | 谁是这个行业的主要参与者？市场份额如何分布？进入壁垒在哪里？ |
| 4 | 政策监管 | 哪些核心政策在塑造这个行业？监管框架和合规要求是什么？未来政策走向如何？ |
| 5 | 技术/模式 | 关键技术路线有哪些？商业模式如何创新？技术成熟度处于什么阶段？ |
| 6 | 趋势与展望 | 行业往哪个方向发展？增长的核心驱动因素是什么？面临哪些关键风险？ |

> core_question 模板是给模型生成研究问题时的参考——每个 task 的 core_question 必须是一个真正的问题，而非主题描述。

### 2.1 政策研究核心维度（policy_argumentation 必须覆盖）

当 `report_type: policy_argumentation` 时，用以下维度**替代**六大商业维度：

| # | 维度 | core_question 模板 |
|---|------|-------------------|
| 1 | 政策法规与标准 | 上位法规、GJB/国标/计价规范有哪些？施行日期与核心要求是什么？ |
| 2 | 建设运用现状 | 建设运用总体态势如何？有哪些公开试点与实践？ |
| 3 | 矛盾问题 | 建设-需求、建设-运用、建设-管理、制度机制层面有哪些公开报道的矛盾？ |
| 4 | 研发管理实践 | 敏捷/DevSecOps/软件工厂、GJB5000 等在公开材料中如何应用？ |
| 5 | 计价与建设模式 | FPA/GJB10162、自主/联合/采购/工厂等模式的公开规则与实践？ |
| 6 | 业务运用与效能 | 运维、迭代、效能评估的公开制度要求与实践？ |
| 7 | 国际对比（专项） | 美军 JADC2、软件工厂等公开材料有哪些可借鉴点？ |
| 8 | 制度机制先例（专项） | 同类制度机制命名与条文结构有哪些公开先例？ |

**任务数量**（policy_argumentation）：

| 档位 | 任务数 | 说明 |
|------|--------|------|
| brief | 6 | 维度 1–6 各 1 任务 |
| standard | 8 | 1–6 + 专项 7–8 |
| deep | 12 | 1–6 各拆 2 子任务 + 专项 |
| ultra | 18 | 1–6 各拆 2–3 子任务 + 专项深描 + 制度缺口专任务 |

**policy 任务 expected_output 强制要求**：须包含「可引用 URL + 标准号/文件名（如有）」，供 bibliography 聚合。

---

### 3. 按行业画像补充专项维度

读取 run-profile.yaml 中的 `industry_profile`，补充以下行业特定研究维度：

| industry_profile | 专项维度 | 说明 |
|---|---|---|
| **healthcare/biopharma** | 药物管线、临床试验、医保准入、专利布局 | 优先检索 CDE/NMPA/FDA 审评与临床数据 |
| **finance** | 监管政策（金融稳定/数据安全）、技术架构、用户渗透率、风控模型 | 优先检索央行/银保监/证监会文件 |
| **consumer** | 消费趋势、渠道分布、品牌格局、用户画像 | 侧重零售数据和消费者调研 |
| **manufacturing** | 产能分布、供应链地图、自动化率、成本结构 | 侧重产能数据和企业财报 |
| **energy** | 能源结构、碳政策、技术路线（光伏/储能/氢能）、项目经济性 | 优先检索能源局/发改委政策 |
| **internet/tech** | 技术架构演进、用户规模、商业模式对比、生态布局 | 侧重 MAU/ARPU 数据和产品矩阵 |
| **policy** | 政策文件、规划目标、财政投入、地方试点 | 优先检索国务院/部委/地方政府文件 |
| **defense_software** | GJB标准、计价规范、软件工厂/DevSecOps、装备科研条例、试点案例 | 优先检索军队公开法规、GJB目录、权威军事媒体；拒绝范文/模板站 |

**跨行业主题处理**：当用户主题跨多个行业（如"AI+医疗"），合并两个行业画像的专项维度，去重后按主题侧重排序。例如"AI+医疗"应以 healthcare 维度为主、internet/tech 维度为辅。

### 4. 每任务必须包含

- `core_question` — 一个以问号结尾的具体研究问题（非主题描述）
- `search_queries` — 2-3 条具体的搜索查询语句（非泛泛的问题描述）
- `priority` — `critical` / `high` / `medium`（见下方优先级定义）
- `expected_output` — 检索完成后预期获得的数据类型

**优先级定义**：

| priority | 含义 | 适用范围 |
|----------|------|---------|
| `critical` | 最先检索，直接支撑用户 focus_sections 或核心结论 | 匹配 focus_sections 的维度、执行摘要所需的宏观数据 |
| `high` | 必须检索，支撑报告核心章节 | 六大核心维度 + 行业画像专项维度 |
| `medium` | 补充检索，丰富报告深度 | 扩展案例、区域对比、情景推演 |

> kb-search 按 priority 降序执行检索：critical → high → medium。同优先级内按 task.id 顺序。

### 5. focus_sections 对任务的影响

当 run-profile.yaml 的 `focus_sections` 非空时：

1. **匹配升级**：与 focus_sections 关键词匹配的维度任务，priority 自动设为 `critical`
2. **查询扩增**：critical 任务的 search_queries 从 2-3 条增加到 4-5 条
3. **中英文强制**：critical 任务必须包含中英文双语查询（不论深度档位）

匹配规则：将 focus_sections 中每个条目与六大维度和行业专项维度的名称做模糊匹配（包含关键词即可），匹配成功即升级。

### 6. 搜索查询编写规范

- 每条查询应包含具体年份（2024/2025/2026），确保检索结果时效性
- 中文查询：`[关键词] [维度] [年份]`，如 `"AI Agent 市场规模 2025 2026"`
- 英文查询：`[keyword] [dimension] [year]`，如 `"AI Agent market size 2025 2030"`
- 优先使用 run-profile.yaml 中的 `key_metrics` 作为查询关键词
- ultra/deep 模式需要中英文双语查询（不同数据源可能侧重不同市场）
- 查询语句应具体到可直接输入搜索引擎，避免泛泛的"研究XX行业"

---

## 输出格式

```yaml
# workspace/sources/[report_id]/research_plan.yaml
report_id: "20260601_ai_agent"
topic: "中国AI Agent行业研究"
generated_at: "2026-06-01T10:35:00"
depth: "standard"
industry_profile: "internet"
persona_profile: "investor"
writing_viewpoint: "投资判断"

tasks:
  - id: "task_01"
    dimension: "行业定义与范围"
    core_question: "AI Agent 行业的边界如何界定？主流分类体系是什么？产业链上下游如何划分？"
    search_queries:
      - "AI Agent 行业定义 分类 2025 2026"
      - "AI Agent 产业链 上中下游 构成"
    priority: high
    expected_output: "行业定义、分类体系、产业链图谱数据"

  - id: "task_02"
    dimension: "市场规模"
    core_question: "全球和中国 AI Agent 市场规模有多大？历史增速和未来预测如何？"
    search_queries:
      - "AI Agent 市场规模 2025 2026 预测"
      - "AI Agent market size 2025 2030 forecast"
      - "中国 AI Agent 市场规模 2025 2026"
    priority: high
    expected_output: "市场规模数据表、增长率、分区域数据"

  - id: "task_03"
    dimension: "竞争格局"
    core_question: "AI Agent 领域的主要参与者是谁？市场份额和竞争态势如何？"
    search_queries:
      - "AI Agent 竞争格局 市场份额 2025"
      - "AI Agent 创业公司 融资 2025 2026"
    priority: high
    expected_output: "市场份额表、主要玩家对比、融资事件"

  - id: "task_04"
    dimension: "技术/模式"
    core_question: "AI Agent 的关键技术路线有哪些？技术成熟度和演进方向如何？"
    search_queries:
      - "AI Agent 技术路线 LLM Agent RAG 2025"
      - "multi agent 技术框架 2025 2026"
    priority: high
    expected_output: "技术路线图、框架对比、成熟度评估"

  - id: "task_05"
    dimension: "政策监管"
    core_question: "哪些核心政策在影响 AI Agent 行业？监管框架和合规要求是什么？"
    search_queries:
      - "AI Agent 政策 监管 2025 2026"
      - "人工智能 管理办法 AI Agent 合规"
    priority: high
    expected_output: "政策时间线、监管要点、合规要求"

  - id: "task_06"
    dimension: "趋势与展望"
    core_question: "AI Agent 行业的发展趋势是什么？增长驱动因素和关键风险有哪些？"
    search_queries:
      - "AI Agent 发展趋势 2026 2030 预测"
      - "AI Agent 增长驱动 机遇 挑战"
    priority: high
    expected_output: "趋势判断、驱动因素分析、风险提示"

  # standard 模式：六大核心维度 + 2 个行业专项
  - id: "task_07"
    dimension: "用户规模与生态（互联网行业专项）"
    core_question: "AI Agent 的用户规模和生态布局现状如何？"
    search_queries:
      - "AI Agent 用户规模 MAU 2025 2026"
      - "AI Agent 生态布局 平台 开发者 2025"
    priority: medium
    expected_output: "用户数据、生态版图、开发者规模"

  - id: "task_08"
    dimension: "商业模式对比（互联网行业专项）"
    core_question: "AI Agent 领域有哪些主流商业模式？各模式优劣如何？"
    search_queries:
      - "AI Agent 商业模式 SaaS API 订阅 2025"
      - "AI Agent business model comparison 2025"
    priority: medium
    expected_output: "商业模式矩阵、定价对比、盈利分析"

# deep 模式在此基础上增加：产业链拆分、区域/赛道、企业案例（共 12 个任务）
# ultra 模式进一步拆分：各维度独立子任务 + 多企业深描 + 情景分析（共 18 个任务）
# brief 模式只保留前 6 个核心维度任务，行业专项维度合并到对应核心维度中
```

> 示例为 standard 档（8 个任务）。deep 和 ultra 按对应任务数量展开，保持相同字段结构。

---

## 输出示例：ultra 模式任务数对照

ultra 模式（18 个任务）的典型拆分方式：

| 基础维度 | 拆分为 |
|---------|--------|
| 市场规模 | task_02a 全球市场 + task_02b 中国市场 + task_02c 细分赛道 |
| 竞争格局 | task_03a 市场份额 + task_03b 进入壁垒 + task_03c 新进入者 |
| 技术/模式 | task_04a 技术路线 + task_04b 商业模式 + task_04c 技术成熟度 |
| 行业专项 | 2-3 个独立专项任务 |
| 新增 | 2 个企业深描 + 1 个情景分析 + 1 个区域对比 |

---

## 保存与调用

1. 从 `workspace/state/<report_id>/report-state.json` 或 `run-profile.yaml` 读取 **同一 report_id**
2. 确保目录存在：`workspace/sources/[report_id]/`
3. 按以上格式生成 research_plan.yaml；文件顶部 `report_id` 字段必须与 state 一致
4. 阶段一应已执行 `state_manager create`；阶段二开始执行 `transition --status researching`
5. 用 `state.set_research_tasks(len(tasks))` 记录任务数；每完成一任务执行 `state_manager research-done`

---

## 与 kb-search 的交互

### 正向流程

kb-search 会读取 `workspace/sources/[report_id]/research_plan.yaml`：
- 为每个 `tasks[].search_queries` 执行知识库检索
- 将结果保存到 `workspace/sources/[report_id]/kb_results/[task_id].md`
- WebSearch 也按 tasks 逐一执行，避免一次性大 query 遗漏
- 按 priority 降序执行：critical → high → medium

### 反馈闭环

当 kb-search 完成检索后，检查各 task 的检索结果质量：

| 情况 | 判定标准 | 处理方式 |
|------|---------|---------|
| 结果充足 | 至少 2 条 A/B 级来源 | 无需处理 |
| 结果不足 | critical/high 任务仅有 C/D 级来源或结果为空 | 为该 task 追加 2 条备用查询（更换关键词组合/角度），重新检索 |
| 数据冲突 | 同一指标在不同来源中差异 >30% | 在 expected_output 中标注"数据存在口径差异"，追加 1 条查询尝试获取官方口径 |

备用查询生成规则：
- 更换关键词组合（如用"市场规模"替代"行业规模"，用"AI Agent"替代"智能体"）
- 更换检索角度（如从"竞争格局"改为"主要参与者"或"头部企业"）
- 更换时间范围（扩大或缩小年份窗口）
- 不得与原 search_queries 完全相同

> 反馈闭环由 kb-search 的检索结果触发，research-planner 本身不主动重新生成计划。若 kb-search 反馈需要补充查询，在当前 research_plan.yaml 中对应 task 的 search_queries 后追加 `fallback_queries` 字段。

---

## 容错

| 场景 | 处理方式 |
|------|---------|
| 用户只提供一句话主题 | 按行业画像别名匹配填充行业特定维度；行业画像未命中（generic）时只覆盖六大核心维度 |
| 行业画像未命中（generic） | 只覆盖六大核心维度，不生成行业专项任务 |
| key_metrics 为空 | 按行业画像默认指标生成查询关键词（如 healthcare→管线数量/临床阶段/医保覆盖，internet→MAU/ARPU/市场份额） |
| focus_sections 为空 | 所有任务按默认 priority 分配，无 critical 级任务 |
| 主题跨多个行业 | 合并所有匹配行业画像的专项维度，去重后按主题侧重排序，标注合并来源 |
| 深度档位无对应行业专项 | 行业专项任务数不足时，从相邻行业画像借调通用维度（如商业模式、用户规模）补充 |
| 用户指定非标准档位 | 映射到 `brief/standard/deep/ultra` 四档之一（优先更高档），在 `depth_note` 说明；禁止写入未注册档位名 |
| 已存在同名 research_plan.yaml | 比较 topic 和 generated_at，若主题相同且生成时间 < 24h，复用现有计划；否则覆盖生成 |
