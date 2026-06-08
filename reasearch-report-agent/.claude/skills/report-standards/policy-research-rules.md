# 研究论证类报告专项规则

> 当 `run-profile.yaml` 的 `report_type: policy_argumentation` 时，阶段二～五**必须**加载本文件。
> 与 `SKILL.md` 反幻觉规则、`depth-rules.md` 分章规则叠加适用；冲突时以本文件的研究论证专项要求为准。

---

## 1. 适用场景

| report_type | 触发关键词（示例） | 不适用 |
|-------------|-------------------|--------|
| `policy_argumentation` | 研究论证、制度机制、体系论证、政策研究、建设运用机制、军用/政务机制 | 市场规模、竞品分析、投资判断类商业报告 |
| `industry_research` | 默认 | — |

---

## 2. 来源分级与 bibliography 要求

### 2.1 来源等级（source_tier）

| 等级 | 类型 | 正文用法 |
|------|------|---------|
| **A** | 法规/国标/军标原文、gov.cn、军队/部委官方发布 | 可直接断言政策要求与标准条款 |
| **B** | 权威媒体、智库、学术期刊、官方解读 | 重要结论需 2 条以上交叉印证 |
| **C** | 行业解读、公众号、企业白皮书 | 标注「据公开解读」；不得单独支撑关键数据 |
| **D（拒绝）** | 范文网、百度文库、毕业设计模板、百科、商业博客、营销软文 | **不得**写入 `bibliography.yaml` |

### 2.2 D 级来源识别（域名/特征）

拒绝写入 bibliography 的示例：

- `fanwen`、`diyifanwen`、`renrendoc`、`book118`、`baidu.com/noteview`
- `baike.baidu.com`、`zhihu.com/p/`（无官方交叉时）
- `blog.csdn.net`、`fanruan.com`（营销/产品文）
- 标题含「建设方案集锦」「模板」「VIP 下载」

### 2.3 bibliography 字段

每条引用必须包含（见 `bibliography.yaml.template`）：

- `id`、`title`、`source_name`、`url`、`source_tier`（A/B/C）
- `accessed_at`、`matched_tasks`、`summary`

**deep/ultra 最低要求**：

- 总条目 ≥ 15（ultra）/ ≥ 10（deep）
- A/B 级条目 ≥ 总条目的 70%
- 每条必须含可访问 `url`（官方 PDF 除外可写文件编号）

---

## 3. 正文与文末引用规范

### 3.1 编号规则

| 位置 | 格式 | 说明 |
|------|------|------|
| **正文** | `[1]`、`[2]` | 纯数字，直观对照文末 |
| **bibliography.yaml 内部** | `id: REF001` | 内部唯一 ID，不直接出现在正文 |
| **文末参考文献** | `[1] 标题. 来源. URL` | 与正文编号一致 |

正文示例：

> ……计价须符合 GJB 10162-2021 要求[3]，并与军装规〔2020〕4 号衔接[4]……

**禁止**在正文使用 `[REF001]`（内部 ID 仅存在于 yaml）。

### 3.2 文末参考文献格式

阶段四收尾**必须**生成「参考文献」节。推荐用脚本从 `bibliography.yaml` 渲染：

```bash
python skills/report-standards/scripts/render_references.py workspace/sources/[report_id]/bibliography.yaml --append ../reports/[文件].md
```

渲染结果示例：

```markdown
## 参考文献

[1] 《军队装备科研条例》. 中国政府网. https://www.gov.cn/... （访问日期：2025-06-03）

[2] GJB 10162-2021《军用软件计价功能项识别方法》. 国家军用标准.

[3] 军用作战软件敏捷研发模式与启示. 安全内参. https://... （访问日期：2025-06-03）
```

**标题规则**：

- 使用**可读人话标题**，不用网页面包屑（如 `> 国务院文件 > 商贸…`）
- 法规：书名 + 文号；标准：标准号 + 全称；报道：文章名

**URL 规则**：

- 网页来源：必须带 URL + 访问日期
- 标准/纸质文件：可省略 URL，保留来源名称

### 3.3 其他要求

1. 政策条文、标准号、数据断言等**必须**标注 `[n]`
2. 正文 `[n]` **不得**超出 bibliography 条目数
3. ultra 每章正文至少引用 **3** 个不同序号（见 `chapter_packs.min_ref_ids`）

---

## 4. 机制命名规范

制度机制建议条目采用可落地命名模板：

```
[对象] + [动作/管控方式] + [制度 | 机制 | 办法 | 规范]
```

示例：

- 军事需求全生命周期闭环管理制度
- 里程碑节点经费管控机制
- 建设模式分级选型与审批机制
- 平战一体化运维运营保障机制

**禁止**仅写抽象概念（如「加强管理」「完善体系」）而不给出机制名称。

对策章节（研发管理、敏捷计价、建设模式、业务运用）每章至少提出 **2** 个具名机制/制度条目。

---

## 5. 标准引用格式

- **首次出现**：全称 + 标准号/文号，如「GJB 10162-2021《军用软件计价功能项识别方法》」「《军用软件计价规范（试行）》（军装规〔2020〕4号）」
- **后文**：可简称「GJB 10162」「军装规 4 号文」
- **施行日期**：法规类首次引用须注明施行日期（若公开可查）

---

## 6. 案例段落结构

每章至少 **1** 个实践案例或标准锚点（`required_case_or_standard`）。案例段落结构：

1. **背景** — 场景与问题（仅公开信息）
2. **做法** — 可观察的措施或标准条款
3. **可借鉴点** — 对制度设计的启示
4. **适用边界** — 何种条件下可推广；不编造涉密细节

---

## 7. 反重复规则

1. 同一结论性表述（如「四大制度体系相互衔接、协同运作」）全文不超过 **2** 次
2. `chapter-context.yaml` 维护：
   - `used_phrases` — 已用核心表述
   - `used_cases` — 已引用案例/标准
   - `used_mechanism_names` — 已提出的机制名称
3. 新章写作前读取上述字段，避免重复案例与机制名

---

## 8. 论证体段落结构

研究论证体优先采用：

```
问题/矛盾 → 成因分析 → 制度缺口 → 机制设计要点 → 实施保障
```

**避免**：

- 产品管理话术（冰山法则、情感需求、LTV/CAC 等）
- 与主题无关的民用产业宏观数据堆砌（如 2010—2020 软件产业收入）
- 无来源的百分比成效宣称（如「成功率提升 27%」）

---

## 9. 大纲骨架（policy_argumentation）

用户未指定提纲时，默认逻辑链：

1. 绪论（背景、目的、范围、概念）
2. 现状与趋势
3. 矛盾问题分析
4. 分专题制度机制（研发管理 / 敏捷计价 / 建设模式 / 业务运用）
5. 政策制度缺口与体系化优化
6. 结论与展望

**不**强制使用商业报告「执行摘要 + 市场规模 + 竞争格局」骨架。

---

## 10. 阶段闸门（与 Agent 配合）

| 阶段 | 硬条件 |
|------|--------|
| 进入阶段四 | `bibliography.yaml` 存在且条目数达标；`research_tasks_done == research_tasks_total` |
| ultra 逐章写作 | `chapter_packs.yaml` + 逐章 `chapter_status: passed`（含 actual_chars、tables_or_charts_count） |
| 标记 done | `state_manager validate-delivery` 通过（内含 word_count + delivery_checks） |
| 导出 PDF/DOCX | `md_export.py` 导出前自动跑 QC（可用 `--skip-quality-gate` 跳过，不推荐） |

写作前执行：

```bash
python .claude/scripts/state_manager.py can-write --report-id <id>
```

交付前执行：

```bash
python .claude/scripts/state_manager.py validate-delivery --report-id <id>
```

`delivery_checks.py` 会叠加 `policy-harness.yaml`（研究论证类）与行业 harness；`--profile` 可省略，由 outline / run-profile 推断。

**同步写作规则**（阶段一后或修改 harness 后）：

```bash
python .claude/skills/report-standards/scripts/run_profile_harness.py sync --report-id <id>
# 或
python .claude/scripts/state_manager.py sync-run-profile-harness --report-id <id>
```

**单报告偏题扩展**（自动并入 policy 校验）：

`workspace/sources/<report_id>/policy-overrides.yaml`（模板见 `policy-overrides.yaml.template`）
