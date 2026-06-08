#!/usr/bin/env python3
"""
document-styles — 将 styles.md 转换为 workspace/state/applied-style.yaml。

将原始文档画像转换为本次报告的应用约束，供 outline-generator 和写作阶段使用。

用法:
  python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md
  python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md --output ../workspace/state/applied-style.yaml
  python skills/document-styles/scripts/convert_to_constraints.py skills/document-styles/styles.md --summary
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import yaml

from _style_common import (
    EXIT_EMPTY_PROFILE,
    EXIT_FILE_NOT_FOUND,
    EXIT_SUCCESS,
    SKILL_DIR,
    find_claude_root,
    find_workspace_root,
    validate_applied_style,
)


def sentence_length_label(distribution: dict) -> str:
    """从分布数据推断句长倾向标签。"""
    short = _pct(distribution.get("short", "0%"))
    long_ = _pct(distribution.get("long", "0%"))
    if short > 50:
        return "short"
    if long_ > 30:
        return "long"
    medium = _pct(distribution.get("medium", "0%"))
    if medium >= 40:
        return "medium"
    return "medium"  # default


def table_density_label(total_tables: int, outline_count: int) -> str:
    """从表格数量和大章节数推断表格密度标签。"""
    if outline_count == 0:
        return "medium"
    ratio = total_tables / max(outline_count, 1)
    if ratio < 1:
        return "low"
    if ratio <= 3:
        return "medium"
    return "high"


def list_usage_label(total_lists: int, total_sentences: int) -> str:
    """从列表数量和句子数推断列表使用频率。"""
    if total_sentences == 0:
        return "medium"
    ratio = total_lists / total_sentences
    if ratio < 0.05:
        return "low"
    if ratio <= 0.15:
        return "medium"
    return "high"


def _pct(s: str) -> float:
    """解析 '45%' -> 45.0"""
    try:
        return float(s.strip().rstrip("%"))
    except (ValueError, AttributeError):
        return 0.0


def convert(styles_data: dict, adjusted_sections: list[str] | None = None) -> dict:
    """将 styles.md 数据转换为 applied-style.yaml 数据。"""
    dp = styles_data.get("document_profile") or {}
    outline_raw = dp.get("structure", {}).get("outline", [])
    tone = dp.get("tone", {})
    presentation = dp.get("presentation", {})
    metadata_blocks = dp.get("metadata_blocks", [])
    industry_signals = dp.get("industry_signals", {})

    # ── 结构约束 ──
    simple_outline = []
    for item in outline_raw:
        entry = {"level": item.get("level", 1), "text": item.get("text", "")}
        simple_outline.append(entry)
        for sub in item.get("subsections", []):
            simple_outline.append({"level": sub.get("level", 2), "text": sub.get("text", "")})

    required_sections = []
    if dp.get("structure", {}).get("has_executive_summary"):
        required_sections.append("执行摘要")

    # ── 基调约束 ──
    sentence_stats = tone.get("sentence_stats", {})
    distribution = sentence_stats.get("sentence_length_distribution", {})
    sent_label = sentence_length_label(distribution)

    # ── 呈现约束 ──
    tables = presentation.get("tables", {})
    total_tables = tables.get("total", 0) if isinstance(tables, dict) else 0
    lists = presentation.get("lists", {})
    total_lists = lists.get("total", 0) if isinstance(lists, dict) else 0
    total_sentences = sentence_stats.get("total_sentences", 0)

    table_label = table_density_label(total_tables, len(simple_outline))
    list_label = list_usage_label(total_lists, total_sentences)

    # ── 元信息 ──
    required_blocks = [b.get("field", "") for b in metadata_blocks if b.get("field")]

    # ── 组装 ──
    result = {
        "profile_status": "generated",
        "source_profile": "skills/document-styles/styles.md",
        "generated_at": date.today().isoformat(),
        "structure_constraints": {
            "outline": simple_outline,
            "required_sections": required_sections,
            "adjusted_sections": adjusted_sections or [],
        },
        "tone_constraints": {
            "conclusion_first": None,  # AI 填充
            "sentence_length": sent_label,
            "terminology_density": None,  # AI 填充
            "stats_reference": {
                "avg_sentence_length_chars": sentence_stats.get("avg_sentence_length_chars"),
                "avg_paragraph_length_chars": tone.get("paragraph_stats", {}).get("avg_paragraph_length_chars"),
            },
        },
        "presentation_constraints": {
            "table_density": table_label,
            "list_usage": list_label,
            "preferred_chart_types": [],  # AI 填充
        },
        "metadata_constraints": {
            "required_blocks": required_blocks,
        },
        "ignored_reference_content": [
            "旧数据",
            "旧公司名",
            "与本次主题无关的章节",
        ],
    }

    export = styles_data.get("export") or {}
    ref_rel = export.get("pandoc_reference_docx")
    if ref_rel:
        result["export_constraints"] = {
            "pandoc_reference_docx": ref_rel,
            "source_file": styles_data.get("source_file", ""),
        }

    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="将 styles.md 转换为 workspace/state/applied-style.yaml",
    )
    parser.add_argument("input", help="styles.md 路径")
    parser.add_argument(
        "-o", "--output",
        default="",
        help="输出 applied-style.yaml 路径 (默认: ../workspace/state/applied-style.yaml)",
    )
    parser.add_argument(
        "--adjusted-sections",
        nargs="*",
        default=[],
        help="章节调整说明, 格式: '原章节名:调整原因'",
    )
    parser.add_argument("--summary", action="store_true", help="仅打印摘要，不写入文件")
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    args = parser.parse_args()

    # ── 输入 ──
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] 文件不存在: {input_path}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    with open(input_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 提取 YAML（跳过前置注释）
    yaml_text = content.split("---", 1)[-1].strip() if "---" in content else content
    try:
        styles_data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as e:
        print(f"[ERROR] YAML 解析失败: {e}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    if not styles_data or styles_data.get("profile_status") != "generated":
        print("[INFO] styles.md 无有效画像（profile_status != generated），跳过约束生成")
        sys.exit(EXIT_EMPTY_PROFILE)

    # ── 转换 ──
    constraints = convert(styles_data, adjusted_sections=args.adjusted_sections)

    # ── 确定输出路径 ──
    output_path: Path | None = None
    if args.summary:
        pass
    elif args.output:
        output_path = Path(args.output)
    else:
        claude_root = find_claude_root()
        workspace_root = find_workspace_root(claude_root)
        output_path = workspace_root / "state" / "applied-style.yaml"

    # ── 验证 ──
    warnings = validate_applied_style(constraints)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("# 本次参考文档应用约束。\n")
            f.write("# 由 convert_to_constraints.py 从 styles.md 自动生成。\n")
            f.write("#\n")
            f.write("# AI 需填充的字段:\n")
            f.write("#   tone_constraints.conclusion_first\n")
            f.write("#   tone_constraints.terminology_density\n")
            f.write("#   presentation_constraints.preferred_chart_types\n")
            f.write("---\n")
            yaml.dump(
                constraints,
                f,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
                indent=2,
                width=120,
            )
        print(f"[OK] 应用约束已写入: {output_path.resolve()}")
    else:
        print(yaml.dump(constraints, allow_unicode=True, sort_keys=False))

    # ── 摘要 ──
    sc = constraints["structure_constraints"]
    tc = constraints["tone_constraints"]
    pc = constraints["presentation_constraints"]
    print(f"\n[摘要] 结构约束: {len(sc['outline'])} 章节, "
          f"必需: {sc['required_sections'] or '无'}")
    print(f"       基调约束: 句长={tc['sentence_length']}, "
          f"结论先行=需AI填充, 术语密度=需AI填充")
    print(f"       呈现约束: 表格密度={pc['table_density']}, "
          f"列表使用={pc['list_usage']}")
    if warnings:
        print(f"       警告 ({len(warnings)}):")
        for w in warnings:
            print(f"         - {w}")

    sys.exit(EXIT_SUCCESS)


if __name__ == "__main__":
    main()
