"""
生成 L2 全链路验证用 docx 模板。

Usage（项目根目录）:
  python .claude/skills/template-fill/scripts/generate_l2_test_template.py
  python .claude/skills/template-fill/scripts/generate_l2_test_template.py -o .claude/skills/template-fill/templates/current.docx
"""

from __future__ import annotations

import argparse
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor


def build_l2_test_template(output_path: Path) -> None:
    doc = Document()

    # 页眉：Mustache
    header = doc.sections[0].header
    header_para = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
    header_para.text = ""
    run = header_para.add_run("{{报告标题}}")
    run.bold = True
    header_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # 页脚：Dollar
    footer = doc.sections[0].footer
    footer_para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    footer_para.text = ""
    footer_para.add_run("保密级别：")
    footer_para.add_run("${confidentiality_level}")
    footer_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    # 标题
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t_run = title.add_run("{{报告标题}}")
    t_run.bold = True
    t_run.font.size = Pt(18)

    doc.add_paragraph("报告日期：{{报告日期}}")
    doc.add_paragraph("")

    # 执行摘要：中文方括号 + 混排格式（验证 run 样式保留）
    doc.add_heading("一、执行摘要", level=1)
    summary = doc.add_paragraph()
    summary.add_run("本报告聚焦")
    bold_run = summary.add_run("【行业名称】")
    bold_run.bold = True
    summary.add_run("，核心结论如下：")
    doc.add_paragraph("【核心结论】")

    # 市场规模：Mustache
    doc.add_heading("二、市场规模", level=1)
    doc.add_paragraph("2024年全球市场规模为 {{全球市场规模_2024}}，中国市场规模为 {{中国市场规模_2024}}。")
    doc.add_paragraph("预计2025-2028年复合增长率为 {{市场增速_CAGR}}。")

    # 竞争格局：英文方括号
    doc.add_heading("三、竞争格局", level=1)
    doc.add_paragraph("主要参与者包括 {{主要企业名单}}。")
    doc.add_paragraph("市场集中度（CR5）为 [CR5市场份额]。")

    # 政策与风险
    doc.add_heading("四、政策与风险", level=1)
    doc.add_paragraph("【政策要点】")
    doc.add_paragraph("主要风险：【主要风险说明】")

    # 表格槽位
    doc.add_heading("五、关键指标一览", level=1)
    table = doc.add_table(rows=4, cols=2)
    table.style = "Table Grid"
    rows = [
        ("指标", "数值/说明"),
        ("全球市场规模", "{{全球市场规模_2024}}"),
        ("中国市场规模", "{{中国市场规模_2024}}"),
        ("主要企业", "{{主要企业名单}}"),
    ]
    for i, (left, right) in enumerate(rows):
        table.rows[i].cells[0].text = left
        table.rows[i].cells[1].text = right

    doc.add_paragraph("")
    doc.add_paragraph("撰写人：${author_name}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    print(f"[OK] 已生成 L2 测试模板: {output_path}")


def main() -> None:
    root = Path(__file__).resolve().parents[4]
    default_out = root / ".claude" / "skills" / "template-fill" / "templates" / "current.docx"
    parser = argparse.ArgumentParser(description="生成 L2 全链路验证用 docx 模板")
    parser.add_argument("-o", "--output", type=Path, default=default_out, help="输出 docx 路径")
    args = parser.parse_args()
    build_l2_test_template(args.output.resolve())


if __name__ == "__main__":
    main()
