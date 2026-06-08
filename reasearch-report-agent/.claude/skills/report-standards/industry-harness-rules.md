# 行业 Harness 约束规则

> 与 `industry-profiles.yaml`（写什么）配合：`industry-harness.yaml` 规定**必须出现什么、禁止什么、如何校验**。
> 所有行业报告阶段一～五须按本文件 + 对应 profile 的 harness 块执行。

---

## 1. 两层画像分工

| 文件 | 职责 |
|------|------|
| `industry-profiles.yaml` | 行业重点章节、指标、图表、风险视角、典型来源 |
| `industry-harness.yaml` | **硬约束**：必备用语、禁用语、指标覆盖、引用规则、交付校验阈值 |

阶段一生成 `run-profile.yaml` 时须写入：

```yaml
selected_profiles:
  industry_profile: healthcare
  industry_harness: healthcare   # 与 profile key 一致，跨行业时取主行业
```

---

## 2. Agent 加载时机

| 阶段 | 动作 |
|------|------|
| 一 | 匹配 `industry_profile` → 加载 harness → 写入 `run-profile.yaml` 的 `harness_rules` 摘要 |
| 二 | 检索时优先 `citation_rules.prefer_sources`；禁止 D 级域（见 policy-research-rules） |
| 三 | 大纲须覆盖 `required_sections.terms` 中足够数量 |
| 四 | 写作 prompt 注入 `writing_rules`；正文满足 `required_terms` / 禁用 `forbidden_terms` |
| 五 | 运行 `delivery_checks.py --industry <key>` |

---

## 3. Harness 字段说明

### required_terms

正文须出现术语列表中的词，总命中次数 ≥ `min_total`（同一词可多次计）。

### forbidden_terms

正文出现任一词即**校验失败**，需改写后重跑。

### required_metrics

当 `from_profile: true` 时，从 `industry-profiles.yaml` 读取 `key_metrics`，正文至少覆盖 `min_count` 项（出现即可，数据宜有 `[n]`）。

### required_sections

全文（含章节标题）须覆盖 `terms` 中至少 `min_count` 个主题词。

### citation_rules

- `body_format`: 正文 `[n]`
- `prefer_sources`: 阶段二检索与 bibliography 优先匹配
- `required_doc_types`（可选）：如法规/标准类词在全文或参考文献中出现次数

### delivery_checks

供 `delivery_checks.py` 使用：

- `min_citations_in_body`
- `min_named_mechanisms`（可选，研究论证/制度类）
- `mechanism_pattern`（可选，正则）

---

## 4. 跨行业主题

主题跨多行业时（如「AI+医疗」）：

1. 主行业 harness 为 **primary**（用户主题侧重）
2. 次行业 harness 的 `required_terms` 取并集，`min_total` 取较大值
3. `forbidden_terms` 取并集（任一触犯即失败）

在 `run-profile.yaml` 记录：

```yaml
selected_profiles:
  industry_profile: biopharma
  industry_harness: biopharma
  secondary_harness: internet
```

---

## 5. 新增行业 Harness 步骤

1. 在 `industry-profiles.yaml` 增加 profile
2. 在 `industry-harness.yaml` 增加同名 `profiles.<key>` 块
3. 在 `outline-generator` 行业调整表补充一行（如有）
4. 用样例报告跑 `delivery_checks.py --industry <key>` 验证

---

## 6. 研究论证类 policy-harness

当 `report_type: policy_argumentation` 时，除行业 harness 外叠加 [`policy-harness.yaml`](policy-harness.yaml)：

- **基线** `report_types.policy_argumentation`：`required_terms`、`required_sections`、`writing_rules`、`citation_rules` 等（与 industry-harness 字段对齐）
- **子类型** `subtypes.<industry_harness>`：如 `defense_software`、`policy`，按 run-profile 的 `industry_harness` 自动合并
- **个案偏题**：`workspace/sources/<report_id>/policy-overrides.yaml` 在 `check_policy_harness` 时自动合并
- 禁用语 / 无来源成效 / 短语重复 / deep·ultra 引用与机制阈值
- bibliography 条目数与 A/B 占比由 `delivery_checks` 按 policy `delivery_checks` 读取
- ultra 与 `chapter_packs.yaml` 联动的按章引用、机制、案例锚点
- `run_profile_harness.py sync` 将 `writing_rules` 写入 `run-profile.yaml`

## 7. 校验命令

```bash
python skills/report-standards/scripts/delivery_checks.py ../reports/xxx.md \
  --report-id <id> \
  --industry defense_software
```

- **`--profile` 可省略**：自动从 `run-profile.yaml`（report_id 一致时）或 `workspace/outlines/<id>_outline.yaml` 读取档位。
- 未指定 `--industry` 时，从 `run-profile.yaml` 读取 `industry_harness`。
- 标记 **done** 或 **导出 PDF/Word** 前须通过：

```bash
python .claude/scripts/state_manager.py validate-delivery --report-id <id>
```
