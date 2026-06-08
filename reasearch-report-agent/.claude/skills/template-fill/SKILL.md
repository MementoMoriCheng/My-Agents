---
name: template-fill
description: 识别 docx 模板中的占位符，按槽位采集数据并填充生成 .docx。当用户上传含 {{}}、【】、[] 等占位符的 Word 模板时使用。仅支持 docx，不支持 PDF 直接填充。
---

# 占位符模板填充

用户上传含占位符的 **docx** 模板时，进入**模板填充模式**：结构由模板固定，按槽位采集数据并写回 Word，保留原版式。

> 填充模式仅支持 **docx**；PDF 模板请转为 docx 或使用 document-styles 文档画像模式输出 Markdown。

## 职责边界

本 skill 只负责 Word 模板占位符识别、槽位采集计划和写回 docx。检测到占位符时，模板结构固定，不使用 `report-standards` 的 Markdown 默认骨架；但每个槽位的事实内容仍必须遵守 `report-standards` 的数据引用与反幻觉规则。

## 依赖

```bash
pip install python-docx pyyaml
```

## 占位符识别规则（混用自动识别）

| 类型 | 示例 |
|------|------|
| Mustache | `{{市场规模_2024}}` |
| Dollar | `${company_name}` |
| 中文方括号 | `【待填写】`、`【竞争格局】` |
| 英文方括号 | `[填写公司名称]`、`[TBD]`、`[市场规模]` |

扫描范围：正文段落 + 表格单元格 + 页眉 + 页脚（v1 不含文本框）。

## 工作流

### 1. 模板入库与提取

1. 将用户上传 docx 保存为 `skills/template-fill/templates/current.docx`
2. 运行提取脚本（`--verbose` 可查看详细扫描范围）：

```bash
# 基础提取
python skills/template-fill/scripts/extract_placeholders.py skills/template-fill/templates/current.docx -o ../workspace/state/slots.yaml

# 详细模式（查看页眉页脚扫描情况）
python skills/template-fill/scripts/extract_placeholders.py skills/template-fill/templates/current.docx -o ../workspace/state/slots.yaml --verbose
```

3. 校验 `slots.yaml` 中的 `template_file` 文件名与当前模板一致，避免沿用旧任务槽位
4. 若 `slots` 非空 → **模板填充模式**；若为空 → 回落 document-styles 文档画像模式
5. **检查并标记不需要的槽位**：将不适用或不需要填充的槽位设为 `skipped`，并记录原因

### 2. 按槽位采集（阶段二）

- 为每个 slot 的 `label` + `fill_hint` + 报告主题生成检索意图
- 优先 kb-search，再 WebSearch
- 将结果写入 `slots.yaml` 的 `value`、`source`、`status`（`filled` 或 `no_data`）
- 遵守 report-standards 反幻觉：无数据时 `value` 写「缺少可核验数据」说明，不编造
- 阶段二结束时不得保留 `pending`；不需要填的槽位使用 `skipped` 并记录原因

### 3. 槽位填充计划（阶段三）

向用户展示槽位表：占位符原文、拟填内容摘要、来源，等待确认。

### 4. 写回 docx（阶段四）

先运行 `--dry-run` 预览确认所有槽位位置可达：

```bash
python skills/template-fill/scripts/fill_template.py \
  --template skills/template-fill/templates/current.docx \
  --slots ../workspace/state/slots.yaml \
  -o ../reports/[主题关键词]_filled_YYYYMMDD.docx \
  --dry-run
```

确认无误后运行正式填充：

```bash
python skills/template-fill/scripts/fill_template.py \
  --template skills/template-fill/templates/current.docx \
  --slots ../workspace/state/slots.yaml \
  -o ../reports/[主题关键词]_filled_YYYYMMDD.docx \
  --audit ../reports/[主题关键词]_slots_YYYYMMDD.yaml
```

脚本会在写回前校验：
- `slots.yaml` 的 `template_file` 必须对应当前模板
- 写入槽位只允许 `filled` 或 `no_data`
- `pending`、空 value 或未知状态会阻止生成，避免交付半成品
- 所有错误一次性报告，不逐一中断
- `-o` 与 `--audit` 若误写到 `.claude/reports/` 或其他目录，会自动改写到工作区根目录 `reports/`

格式保留规则（填充链路**不**统一改字体，与模板保持一致）：
- 占位符完整位于同一段落 run 内时，只替换该 run 文本，保留该 run 的字体、加粗、颜色、字号
- 若 Word 将一个占位符拆成多个 run：新内容写入占位符起始 run（继承该 run 样式），占位符前/后的 run 各自保留原文与样式，**不会**把整段合并到单个 run
- 字体与版式以模板 docx 为准；若模板样式已统一为宋体，填充后亦保持一致。如需全篇宋体，请在模板中设置「正文/标题」样式，而非在填充脚本中强制覆盖

### 5. 输出（阶段五）

- 主交付：`reports/[主题关键词]_filled_YYYYMMDD.docx`
- 审计副本：`reports/[主题关键词]_slots_YYYYMMDD.yaml`（复制填充后的 slots.yaml）
- 路径规则：最终文件统一在工作区根目录 `reports/`；若当前目录是 `.claude`，命令中使用 `../reports/`。脚本会自动纠偏错误输出路径，但不会删除误放文件。

## slots.yaml 字段说明

| 字段 | 说明 |
|------|------|
| `id` | 槽位唯一 ID |
| `raw` | 占位符原文（含括号） |
| `label` | 去壳后的语义名 |
| `pattern_type` | mustache / dollar / bracket_cn / bracket_en |
| `location` | paragraph / table / header / footer 位置 |
| `fill_hint` | 填充提示 |
| `value` | 填充内容 |
| `source` | 数据来源 |
| `status` | pending / filled / skipped / no_data |

状态含义：
- `filled`：有可核验内容，允许写入
- `no_data`：无可核验数据，`value` 写明缺口说明，允许写入
- `skipped`：确认不填，脚本跳过
- `pending`：未完成，禁止生成最终 docx

## 边缘情况处理

| 场景 | 处理方式 |
|------|---------|
| **密码保护的 docx** | python-docx 无法打开加密文档。请用户先解密后再上传 |
| **损坏的 docx** | 脚本检测 ZIP 格式和 `word/document.xml` 存在性。无效文件报错退出 |
| **超大模板（>500 个占位符）** | 提取脚本正常运行，但填写阶段建议分批确认。SKILL.md 中的阶段二按优先级排序 |
| **页眉/页脚中的占位符** | v2 开始支持。`location.type` 为 `header` 或 `footer` |
| **嵌套表格** | 递归扫描单元格内的子表格，`table_index` 使用复合键（如 `0_1_2`）避免索引冲突 |
| **混合占位符类型** | 4 种模式混用自动识别。纯数字 `[123]` 被过滤（视为正文引用而非占位符） |
| **占位符跨多个 run** | 替换时定位跨越范围，只替换该区间，保留前后 run 的局部样式 |
| **模板文件不匹配** | slots.yaml 的 `template_file` 与当前模板文件名不一致时，阻止填充防止错乱 |

## AI 填充注意事项

提取完成后，AI 需要：

1. **检查页眉/页脚槽位**：`location.type` 为 `header` 或 `footer` 的槽位可能包含公司名称、保密级别等元信息，注意填写
2. **谨慎区分 `no_data` 与 `skipped`**：
   - `no_data`：主题相关但检索未找到可核验数据，value 应写明确缺口说明
   - `skipped`：该槽位与当前主题无关，确认不填
3. **每个槽位的 `source` 字段**：即使是 `no_data` 也应说明「检索范围」，帮助用户判断

## 与 document-styles 的关系

- **模板填充模式**：结构固定，不重组章节；可选参考 document-styles 的 `tone` 调整槽位内文风格
- **文档画像模式**：无占位符时使用，输出 Markdown
- 两者不同时决定结构；检测到占位符时填充模式优先
