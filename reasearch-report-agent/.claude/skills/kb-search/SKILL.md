---
name: kb-search
description: 内部知识库检索。优先使用 MCP 工具 kb_list/kb_search，不可用时通过 CLI 脚本查询。当 research_plan.yaml 已生成、需要采集信息或知识库检索时，必须使用本技能。
---

# 内部知识库检索

> 数据源优先级：内部知识库 > 政府/官方数据 > 行业报告 > 财经媒体 > 社交媒体

## 职责边界

本 skill 负责：发现知识库、执行检索、将结果写入标准化文件、整理来源和可信度评级。

本 skill **不负责**：生成报告正文、决定章节结构、写最终交付文件、执行 WebSearch（WebSearch 由调用方按 research_plan.yaml 同步执行，两者结果在采集阶段末尾合并）。

---

## MCP 可用性检查

在每次检索前，按以下步骤判断 MCP 知识库工具是否可用：

1. **检查会话工具列表**：查看当前会话的 `available_tools` 中是否存在名称包含 `kb_list`、`kb_search` 的工具
2. **若有 MCP 工具** → 直接调用 MCP 工具，跳过 CLI
3. **若无 MCP 工具，但有 CLI 脚本** → 使用 CLI 回退（见下方命令）
4. **若 MCP 工具调用报错**（如连接超时、session 失效）→ 降级到 CLI，并在结果中标注引擎为 `cli_fallback`

> MCP 服务 URL 配置见本目录下的 [mcp.json](mcp.json)。该文件供 CLI 脚本读取；IDE（Cursor / Claude Code）的 MCP 工具由 IDE 自身的 MCP 设置加载，两者独立配置。若 IDE 侧 MCP 不可用，CLI 脚本仍可通过 mcp.json 连接服务。

---

## MCP 工具（优先）

**知识库工具可用时：**

1. **列出知识库**：调用 `kb_list`，获取可用知识库的 ID 和名称
2. **执行检索**：调用 `kb_search`，参数建议：

| 档位 | topK | 说明 |
|------|------|------|
| brief | 3–5 | 仅核心数据 |
| standard | 5–8 | 覆盖六大维度 |
| deep | 8–15 | 每章至少 1 次专项 |
| **ultra** | **15–20** | 每章至少 2 次专项，关键维度用上限值 |

`similarityThreshold` 默认不设置，以获取更多结果。当结果质量偏低时可降低阈值（如设 0.3）。

3. **结果处理**：
   - 标记为 **内部数据源**，评级 **A+**（最高优先级）
   - 来源格式：`[知识库名称, YYYY-MM-DD, 内部数据]`

---

## CLI 备用（MCP 不可用时）

在 `.claude` 目录下执行：

```bash
# 1. 先列出可用知识库（获取 ID 才能搜索）
python skills/kb-search/scripts/kb_query.py list

# 2. 用获取到的 ID 执行搜索
python skills/kb-search/scripts/kb_query.py search <ids> <query>
python skills/kb-search/scripts/kb_query.py search <ids> <query> --topK 10
python skills/kb-search/scripts/kb_query.py search <ids> <query> --topK 20 --threshold 0.3

# 3. 检查服务健康状态
python skills/kb-search/scripts/kb_query.py health

# 4. 发现可用 MCP 工具
python skills/kb-search/scripts/kb_query.py tools
```

**CLI 参数完整说明**：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `ids` | 必填 | 知识库 ID，多个用逗号分隔（如 `6,484899142238209`） |
| `query` | 必填 | 搜索查询语句 |
| `--topK` | 5 | 返回结果数量 |
| `--threshold` | 0.0 | 相似度阈值（0.0-1.0），降低可获更多结果 |
| `--model` | 无 | 指定模型 ID |

> CLI 脚本只输出 JSON 到 stdout。模型需将其解析后按下方"结果写入规范"保存为文件。

---

## 按 research_plan.yaml 执行检索（推荐）

当 `workspace/sources/[report_id]/research_plan.yaml` 存在时，优先按研究计划执行检索：

1. 读取 research_plan.yaml，获取 `tasks` 列表
2. 按 priority 降序执行：`critical` → `high` → `medium`
3. 对每个 `task`，用其 `search_queries` 逐一执行检索（MCP 优先，CLI 备用）
4. 将结果按下方"结果写入规范"保存到 `workspace/sources/[report_id]/kb_results/[task_id].md`
5. 每完成一个 task，调用 `python .claude/scripts/state_manager.py task-done --task-id <task_id>` 更新进度
6. 未找到 research_plan 时，回退到下文的泛化检索

---

## 结果写入规范

每次检索完成后，将结果写入 `workspace/sources/[report_id]/kb_results/[task_id].md`，**统一使用以下模板**：

```markdown
# [task_id] [dimension 名称]

**检索时间**：YYYY-MM-DD HH:MM
**检索引擎**：mcp / cli_fallback
**检索查询**：
- "查询语句 1"
- "查询语句 2"

**结果评级**：[A+ / A / B / C / D]

---

## 检索结果

### 来源 1：[知识库名称]
- **评级**：A+
- **时间**：YYYY-MM-DD
- **摘要**：[2-3 句话概括关键信息]
- **关键数据**：
  - [指标1]：[数值]（[年份]）
  - [指标2]：[数值]（[年份]）
- **原文片段**：
  > [关键段落的原文引用]

### 来源 2：[来源名称]
- **评级**：B
- **时间**：YYYY-MM-DD
- **摘要**：[关键信息概括]

---

## 数据状态
- **充足度**：充足 / 部分不足 / 严重不足
- **数据冲突**：无 / 有（列出冲突指标和差异）
- **备注**：[补充说明]
```

> 每条来源均需标注评级。当多个来源对同一指标给出不同数值时，在"数据冲突"中列出差异并标注口径。

**研究摘要聚合**：所有 task 检索完成后，生成 `workspace/sources/[report_id]/research_summary.md`，按维度汇总关键发现、数据冲突和不足缺口。此文件由 outline-generator 阶段三消费。

---

## 空结果与低质量结果处理

| 情况 | 判定标准 | 处理方式 |
|------|---------|---------|
| 结果充足 | 至少 2 条 A/B 级来源 | 正常保存，数据状态标记"充足" |
| 结果不足 | critical/high 任务仅有 C/D 级来源或结果为空 | ① 降低 `similarityThreshold`（如 0.3→0.0）重试；② 仍不足则触发 research-planner 反馈闭环（追加 fallback_queries）；③ 标记数据状态"部分不足" |
| 结果为空 | 所有查询返回 0 条结果 | 标记数据状态"严重不足"，在备注中说明"建议通过 WebSearch 或行业报告补充" |
| 数据冲突 | 同一指标在不同来源中差异 >30% | 列出所有来源和数值，注明口径差异，标记数据状态"有数据冲突" |

**反馈闭环对接**：当 critical/high 任务经降低阈值重试后仍为"结果不足"时：
1. 在对应 `kb_results/[task_id].md` 的备注中写明"建议追加 fallback_queries"
2. 回到 research_plan.yaml，在该 task 的 `search_queries` 后追加 `fallback_queries` 字段（按 research-planner 的备用查询生成规则）
3. 用 fallback_queries 重新检索，结果追加到同一 kb_results 文件中

---

## 按深度档位泛化检索（无 research_plan 时回退）

当 research_plan.yaml 不存在时，按以下策略生成泛化查询并检索：

| 档位 | kb topK | 泛化查询数 | 查询生成规则 |
|------|---------|-----------|------------|
| brief | 3–5 | 6 | 按报告主题 + 六大维度各 1 条 |
| standard | 5–8 | 10 | 六大维度各 1 条 + 行业关键词补充 4 条 |
| deep | 8–15 | 15 | 六大维度各 1 条 + 行业专项各 1 条 + 区域/企业补充 |
| **ultra** | **15–20** | **25+** | 六大维度各 2 条（中英文）+ 行业专项各 1-2 条 + 区域/企业/情景各 1 条 |

> 泛化查询由 kb-search 自身根据报告主题和行业画像生成，格式遵循 research-planner 的搜索查询编写规范。结果仍按上方"结果写入规范"保存，task_id 使用 `generic_01`、`generic_02` 等编号。

**ultra 模式注意**：
- 不要依赖单次大 query；按维度拆分为多次 `kb_search`
- 每批检索结果保存为独立文件，便于阶段四按章节引用
- "章节素材包"概念属于阶段三 outline-generator 的职责——届时 outline-generator 会按已确认大纲将 kb_results 分配到各章节

---

## 信息评级

| 级别 | 来源 | 判定标准 |
|------|------|---------|
| **A+** | 内部知识库数据 | 企业直接上传的内部文档、数据库、研报 |
| **A** | 政府官网、上市公司财报 | 官方发布的统计数据、年报、公告 |
| **B** | 行业协会、头部咨询公司报告 | 有公信力的第三方机构发布的付费/公开报告 |
| **C** | 财经媒体、行业自媒体 | 有一定专业性的媒体报道和分析 |
| **D** | 个人博客、社交媒体 | 来源不明、权威性低的内容 |

> 评级时优先看来源机构而非内容质量。同一来源中的不同数据点可能因口径不同而价值不同。

---

## 扩展指南

新增 MCP 工具脚本时遵循以下约定：

### 脚本模式

每个工具是一个自包含的 Python 脚本，包含：

1. **函数 API** — 每个操作封装为独立函数
2. **CLI 接口** — argparse 子命令（`list`、`search`、`health`、`tools`）
3. **MCP 配置加载** — 从 skill 根目录的 `mcp.json` 读取（即 `scripts/` 的上级目录）
4. **会话缓存** — 单次进程运行期间复用 MCP 会话
5. **错误处理** — 明确的错误信息 + 非零退出码

### 命名

- 脚本文件：`{domain}_query.py`（snake_case）
- 函数：`{verb}_{noun}()` 用于操作，`list_{resources}()` 用于列表
- CLI 子命令：名词为主（`list`、`search`、`health`、`tools`）

### MCP 协议

JSON-RPC 2.0 over SSE。会话生命周期：

```
initialize → send initialized notification → call tools
                 ↑ 会话缓存，进程内复用
```
