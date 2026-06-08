---
name: report-standards
description: 参考型技能——商业报告的质量底线、Mermaid 规范、行业适配指引、篇幅档位和反幻觉规则。不直接响应用户查询，由其他 skill 和 agent 按需读取。当需要确认深度参数、图表规范、画像规则或错误处理策略时，加载本技能对应章节。
---

# 报告撰写标准

> **本 skill 为参考型技能**——集中管理报告质量相关的配置和规范，由其他 skill 和 Agent 按需读取。不直接执行任何操作，不响应用户查询。
>
> 章节结构由 `outline-generator` 生成；模板填充模式下结构以 `template-fill` 为准。
> **无论哪种模式，数据引用 / Mermaid / 反幻觉规范始终适用。**

---

## 快速导航

| 你需要... | 读取文件/章节 | 适用场景 |
|----------|-------------|---------|
| 确定深度档位（brief/standard/deep/ultra） | 本文 [深度档位参数](#深度档位参数) + `depth-profiles.yaml` | 阶段一（research-report-agent） |
| 识别报告类型（商业 vs 研究论证） | 本文 [报告类型识别](#报告类型识别) + `policy-research-rules.md` | 阶段一（research-report-agent） |
| 识别行业画像 | `industry-profiles.yaml` | 阶段一（research-report-agent） |
| 加载行业 Harness 约束 | `industry-harness.yaml` + `industry-harness-rules.md` | 阶段一～五 |
| 识别用户身份画像 | `persona-profiles.yaml` | 阶段一（research-report-agent） |
| 生成 run-profile.yaml | 本文 [画像加载规则](#画像加载规则) | 阶段一（research-report-agent） |
| 确定章节骨架和深度参数 | 本文 [深度档位参数](#深度档位参数) | outline-generator（阶段三） |
| 确定检索量（topK / WebSearch 次数） | `depth-profiles.yaml` | kb-search + WebSearch（阶段二） |
| 编写 Mermaid 图表 | 本文 [Mermaid 规范](#mermaid-图表使用规范) | 阶段四（research-report-agent） |
| ultra 分章写作控制 | `depth-rules.md` | 阶段四（research-report-agent） |
| 字数校验 | `depth-rules.md` + `scripts/word_count.py` | 阶段五（research-report-agent） |
| 交付质量校验 | `scripts/delivery_checks.py` | 阶段四末尾 / 阶段五前 |
| 渲染文末参考文献 | `scripts/render_references.py` | 阶段四收尾 |
| 处理错误/异常场景 | 本文 [错误处理规范](#错误处理规范) | 全部阶段 |
| 行业-身份组合写法参考 | 本文 [画像组合示例](#画像组合示例) | 阶段四（research-report-agent） |

---

## 职责边界

本 skill **负责**：
- 集中管理深度参数、行业画像、身份画像等配置文件
- 定义 Mermaid 图表规范和反幻觉规则
- 提供结构优先级链和画像加载规则
- 定义通用错误处理策略

本 skill **不负责**：
- 执行知识库检索（由 `kb-search` 完成）
- 生成报告大纲（由 `outline-generator` 完成）
- 撰写报告正文（由 `research-report-agent` 阶段四完成）
- 导出 PDF/DOCX（由 `document-export` 完成）
- 模板填充（由 `template-fill` 完成）

**专项规则文件**：
- [`depth-rules.md`](depth-rules.md)：篇幅档位、deep/ultra 分章写作、章节任务包、章节验收和字数校验
- [`policy-research-rules.md`](policy-research-rules.md)：`report_type: policy_argumentation` 时的来源分级、机制命名、REF/参考文献、论证体规范
- [`industry-harness.yaml`](industry-harness.yaml) + [`industry-harness-rules.md`](industry-harness-rules.md)：**各行业硬约束**（必备用语、禁用语、指标/主题覆盖、交付阈值）
- [`depth-profiles.yaml`](depth-profiles.yaml)：四档深度参数的结构化配置
- [`industry-profiles.yaml`](industry-profiles.yaml)：行业画像，决定"写什么重点"
- [`persona-profiles.yaml`](persona-profiles.yaml)：用户身份画像，决定"写给谁看"

---

## 结构优先级链

当多个结构来源同时存在时，按以下优先级决定最终章节结构：

```
用户明确要求  >  参考文档画像  >  本次运行画像  >  默认身份/行业画像  >  主题行业推断
```

具体判断流程：

1. 用户明确指定的章节/结构 → 直接采用，不可被覆盖
2. 文档画像模式下，`applied-style.yaml` 含 `profile_status: generated` 且 outline 非空 → 以此为主骨架，run-profile 补充指标和风险视角
3. `run-profile.yaml` 含 `profile_status: generated` → 使用本次运行画像
4. 运行画像缺字段 → 从 `persona-profiles.yaml` + `industry-profiles.yaml` 补齐
5. 仍未命中 → 按主题关键词推断行业，使用行业画像的默认 `focus_sections` 组合章节
6. 以上均不适用 → 由 `outline-generator` 按通用骨架 + 行业/身份调整生成

> 自由撰写模式不得读取或沿用旧 `styles.md` 或 `applied-style.yaml`；`profile_status: empty` 与注释示例不构成有效画像。

---

## 报告类型识别

阶段一除行业/身份画像外，必须判定 `report_type` 并写入 `run-profile.yaml`：

| report_type | 默认流程 | 额外加载 |
|-------------|---------|---------|
| `industry_research` | 商业行业研究（市场规模、竞争格局等） | 仅 `SKILL.md` |
| `policy_argumentation` | 研究论证（矛盾—机制—集成） | **`policy-research-rules.md`** + `research-planner` 政策维度 |

**判定为 `policy_argumentation` 的条件**（满足任一）：

- 用户明确要求「研究论证」「体系论证」「制度机制研究」
- 主题含：制度机制、建设运用机制、政策研究、军用软件建设运用、政务机制设计等
- 用户提供提纲结构为：绪论 → 矛盾分析 → 制度机制 → 政策缺口（非商业报告骨架）

**画像联动**：

- 主题含军用/国防软件/GJB → `industry_profile: defense_software`
- 研究论证类 → `persona_profile: policy_argumentation`（除非用户指定其他身份）
- 用户指定提纲时，`report_type` 仍为 `policy_argumentation`，结构以用户提纲为准

---

## 画像加载规则

阶段一选定报告主题后，先生成 `workspace/state/run-profile.yaml`。生成流程：

1. **匹配行业画像**：按用户主题关键词匹配 `industry-profiles.yaml` 中的 aliases，未命中使用 `generic`；军用/国防软件主题优先 `defense_software`
2. **匹配身份画像**：用户明确说"给投资人/政府/高管/..."时匹配 `persona-profiles.yaml`；研究论证类默认 `policy_argumentation`；否则默认 `general_business`
3. **判定 report_type**：见上文 [报告类型识别](#报告类型识别)
4. **合并生成 run-profile.yaml**：写入行业画像、**industry_harness**（与 profile key 一致）、身份画像、report_type、writing_viewpoint、focus_sections、key_metrics、`harness_writing_rules`（行业 + 论证类时叠加 policy-harness，可用 `run_profile_harness.py sync` 补同步）

`run-profile.yaml` **有效条件**（七项必须全部满足）：
- `profile_status: generated`
- `report_id` 非空，且与 `workspace/state/<report_id>/report-state.json` 一致（仅来自 `state_manager create`）
- `input.depth_profile` 为 `brief` / `standard` / `deep` / `ultra` 之一，且与 `report-state.json` 的 `depth` 一致
- `report_type` 为 `industry_research` 或 `policy_argumentation`
- `selected_profiles.industry_profile` 非空
- `selected_profiles.industry_harness` 非空（通常与 industry_profile 相同；跨行业时为主行业 key）
- `selected_profiles.persona_profile` 非空
- `writing_viewpoint` 非空

禁止自定义深度档位名（如 `deep_extended`）；用户要求介于两档之间时，选用**更高一档**并在 `input.depth_note` 中说明理由。

若 `run-profile.yaml` 为 `empty`，只能使用默认画像兜底，不得把它当成本次画像。

**动态补充**：阶段二检索发现的新政策、新监管重点、新指标，可追加到 `dynamic_overrides.from_retrieval`。

**大纲标注要求**：生成大纲时必须在 Markdown 版本中标注画像来源：

```markdown
**报告类型**：[industry_research / policy_argumentation]
**行业画像**：[profile_key / label]
**用户身份画像**：[profile_key / label]
**写作视角**：[投资判断 / 研究论证 / 战略决策 / 客户沟通 / 研究归档等]
**本次画像来源**：`workspace/state/run-profile.yaml`
```

---

## 深度档位参数

档位结构化参数见 [`depth-profiles.yaml`](depth-profiles.yaml)。以下为快速参考：

| 档位 | 目标字数 | 章节数 | 每章字数 | WebSearch | kb topK | 分章写入 |
|------|---------|--------|---------|-----------|---------|---------|
| brief | 3K–5K | 4–6 | 300–500 | ≥6 | 3–5 | 否 |
| standard | 8K–15K | 6–8 | 800–1,500 | ≥10 | 5–8 | 否 |
| deep | 15K–25K | 8–12 | 1,500–2,500 | ≥15 | 8–15 | **是** |
| ultra | **40K–55K** | **12–18** | **2,500–4,000** | **≥25** | **15–20** | **是** |

**档位选择**：阶段一按用户表述匹配。用户说"5万字/完整行业报告" → ultra；"深度/详细/全面" → deep；"标准/常规" → standard；"简报/摘要/快速" → brief。完整 aliases 见 `depth-profiles.yaml`。

**长报告两条路径**（详见 `depth-rules.md`「长报告写作路径」）：
- **deep（1.5万–2.5万）**：逐章追加 + `chapter-context` 防重复；**不需要** `chapter_packs` / `chapter_status`；**禁止**一次性写完
- **ultra（4万+）**：在 deep 要求之上，**必须** `chapter_packs` + `chapter_status`，未验收不得下一章
- **2.5万–4万**：无中间档；默认升级 ultra，或把目标压到 ≤2.5 万用 deep
- 禁止因总字数多而建议拆分为多份子报告

---

## Mermaid 图表使用规范

> **优先使用 Mermaid**，不生成 PNG 图片。
>
> **x-axis 引号规则**：`xychart-beta` 的 x-axis 标签中，非纯数字（中文、英文单词、含空格/符号）必须用双引号包裹，
> 否则解析器报错。示例：`["比利时", "英国", "New York", "Q1(万元)"]` ✅

| 数据类型 | 推荐图表 | 示例场景 |
|---------|---------|---------|
| 时间序列（市场规模、增速） | xychart-beta | 历年市场规模变化 |
| 结构占比（份额、构成） | pie / 表格 | 市场份额分布 |
| 多项对比（厂商、区域） | bar / 表格 | 竞品参数对比 |
| 关系/流程（产业链） | graph / flowchart | 产业链结构 |

### 趋势数据 → xychart-beta

```mermaid
xychart-beta
    title "市场规模趋势（亿元）"
    x-axis ["2021", "2022", "2023", "2024", "2025E"]
    y-axis "规模" 0 --> 10000
    bar [1200, 2100, 3800, 6000, 8500]
```

### 关系/流程 → graph

```mermaid
graph TD
    A[上游：原材料] --> B[中游：制造]
    B --> C[下游：销售]
```

### 占比数据 → pie

```mermaid
pie title 市场份额分布
    "品牌 A" : 35
    "品牌 B" : 28
    "品牌 C" : 20
    "其他" : 17
```

---

## 行业适配指引

优先使用 `industry-profiles.yaml` 中的行业画像（含 focus_sections、key_metrics、preferred_charts、risk_lens、avoid 规则）。下表为兜底速查：

| 行业类型 | 建议重点章节 | 典型指标/呈现 |
|---------|------------|--------------|
| 制造业/硬科技 | 产能、产业链、成本结构、国产化率 | 工艺流程 graph、产能表 |
| 消费/零售 | 渠道、品牌、价格带、用户画像 | 份额 pie、区域 bar |
| 金融/保险 | 监管、资产质量、利差、风险敞口 | 指标对比表、政策时间线 |
| 医疗/生物医药 | 管线、临床、集采/医保、合规 | 阶段 pipeline 表 |
| 能源/公用事业 | 政策、装机、电价、碳约束 | 装机趋势 xychart |
| TMT/互联网 | 用户规模、变现、竞争、监管 | MAU/ARPU 表、生态 graph |

章节命名应体现行业特色（如医疗用「管线与临床进展」而非泛化「竞争格局」——若数据支持）。

---

## 用户身份写法差异

用户身份画像来自 `persona-profiles.yaml`，影响同一主题下的写作重点。写作时不仅替换措辞，必须让章节重点、指标选择、风险排序和建议方式体现身份差异。

| 用户身份 | 写作重点 | 建议方式 |
|---------|---------|---------|
| 投资人 | 市场空间、增长确定性、竞争壁垒、估值影响、退出路径 | 先给投资判断，再列关键假设和风险 |
| 企业高管 | 战略位置、资源配置、竞争优势、执行节奏 | 强调取舍、优先级和落地路径 |
| 政府 / 园区 | 政策依据、产业带动、招商价值、就业税收、治理风险 | 强调承接条件、公共价值和风险治理 |
| 销售 / 市场 | 客户痛点、卖点、竞品差异、渠道打法 | 输出客户沟通要点和市场动作 |
| 产品经理 | 用户场景、功能机会、竞品差异、验证路径 | 输出产品机会和优先级 |
| 研究员 / 分析师 | 数据口径、方法、假设、来源完整性、不确定性 | 强调可复核、分情景和反例 |

---

## 画像组合示例

同一主题因身份不同而改变报告重点。以下为参考示例（完整画像参数见 `industry-profiles.yaml` + `persona-profiles.yaml`）：

### 创新药行业 + 投资人

- 章节更关注：适应症空间、管线价值、临床阶段、商业化峰值、估值影响、退出路径
- 指标优先：适应症人群、临床终点、峰值销售额、医保覆盖、竞品进度、现金流压力
- 语气：判断明确，风险前置，避免把早期管线写成确定收入
- 建议：是否值得继续跟踪/投资，关键催化剂和否决条件是什么

### 创新药行业 + 政府 / 园区

- 章节更关注：政策匹配、产业链补强、企业梯队、平台能力、招商项目、公共价值
- 指标优先：企业数量、研发投入、就业税收、平台数量、项目落地条件、政策覆盖
- 语气：稳健审慎，强调产业带动和治理风险
- 建议：适合引进哪类项目，园区需要补哪些平台和配套

### 创新药行业 + 企业高管

- 章节更关注：战略定位、赛道取舍、竞品差异、BD/自研选择、商业化资源配置
- 指标优先：管线阶段、差异化终点、销售能力、研发投入、合作交易、市场准入
- 语气：结论先行，强调资源配置和执行路径
- 建议：优先投入什么、放弃什么、何时验证下一阶段决策

### 新能源行业 + 销售 / 市场

- 章节更关注：客户痛点、采购场景、竞品卖点、渠道结构、客户异议处理
- 指标优先：客户成本、回本周期、稳定性、服务半径、交付周期、价格带
- 语气：客户导向，少讲宏观口号，多讲场景证据
- 建议：目标客户分层、核心话术和市场切入动作

---

## 常见报告类型快速指引

| 用户说... | 报告类型 | 重点章节 | 典型结构 |
|-----------|---------|---------|---------|
| "分析 XX 市场" | 市场分析报告 | 规模、增速、竞争格局、趋势 | 行业概况 → 市场规模 → 竞争格局 → 产业链 → 趋势 → 风险 |
| "研究 XX 公司" | 企业研究报告 | 业务模式、财务表现、竞争优势、风险 | 公司概况 → 业务分析 → 财务分析 → 竞争壁垒 → 风险 |
| "对比 A 和 B" | 竞品对比报告 | 产品、价格、市场份额、策略差异 | 行业背景 → 多维对比表 → 优劣势分析 → 选择建议 |
| "XX 行业趋势" | 趋势研究报告 | 驱动因素、技术演进、政策影响、预测 | 现状 → 驱动因素 → 关键技术 → 政策 → 预测 |
| "最新政策变化影响" | 政策解读报告 | 政策内容、行业影响、合规建议 | 政策概述 → 要点解读 → 影响分析 → 应对建议 |
| "制度机制/研究论证" | 研究论证报告 | 矛盾问题、制度机制、政策缺口、实施路径 | 绪论 → 现状 → 矛盾 → 分专题机制 → 缺口与集成 → 结论 |
| 其他主题 | 通用商业分析 | 按主题关键词推断行业后使用行业画像默认骨架 | 执行摘要 → 行业概况 → 关键分析 → 结论与建议 |

---

## 错误处理规范

| 情况 | 处理方式 |
|------|---------|
| 搜索结果数据冲突 | 列出所有来源和数值，说明差异原因（口径/统计方法不同） |
| 关键数据搜索不到 | 标注"数据待补充"，说明建议的获取渠道 |
| 用户需求过于宽泛 | 告知用户可聚焦的具体方向（参考 research-planner 的任务分解），由用户选择后重新进入阶段一 |
| 报告篇幅与档位不匹配 | 按 `depth-profiles.yaml` 对照：不足则分章扩写；ultra 禁止建议拆分 |
| ultra 总字数未达 4 万 | 对最短 2–3 章定向扩写，再运行 `word_count.py` 校验 |
| ultra 缺少章节任务包 | 暂停阶段四，先生成 `chapter_packs`，不得直接写长文 |
| ultra 章节验收未通过 | 按 `chapter_status` 中的 `issues` 补齐当前章，再进入下一章 |
| deep/ultra 无 bibliography | 禁止进入阶段四；先完成阶段二聚合引用 |
| delivery_checks 未通过 | 按脚本输出的 issues 修复后重跑，禁止 `transition --status done` |
| policy 报告使用 D 级来源 | 从 bibliography 移除，更换 A/B 级来源后重写相关段落 |
| 文档画像缺少应用约束 | 从 `styles.md` 重新生成 `applied-style.yaml`；若仍无有效结构，则回退行业推断并说明 |
| 参考文档结构与主题不匹配 | 保留文风、重组结构，文首注明「结构已按主题调整」 |

---

## 反幻觉规则

以下规则适用于所有模式、所有阶段：

1. **所有数据断言必须有来源**：数值、百分比、排名、时间节点——缺一不可凭空编造
2. **标注不确定性**：预测值使用"预计/估算/预测"，标注假设条件
3. **区分事实与观点**：事实陈述标注来源，分析观点标注"我们认为/分析认为"
4. **数据口径一致**：同一报告中同一指标使用同一口径（如"市场规模"统一为含税/不含税）
5. **不编造引用**：正文 `[n]` 必须对应 `bibliography.yaml` 中存在的条目（`cite_no` 或 REF 序号）

---

## 报告导出

Markdown 导出 PDF/Word 由 `document-export` 独立负责。阶段四完成后：

- 文档画像/自由撰写模式：由阶段四 Agent 调用 `document-export/scripts/md_export.py` 导出
- 模板填充模式：直接交付 docx，不走 Markdown 导出
- 导出失败不阻断主交付，必须保留 `.md` 源文件
