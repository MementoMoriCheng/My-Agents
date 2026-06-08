"""
从 docx 模板中提取占位符，写入 slots.yaml。

支持正文段落、表格单元格、页眉、页脚。

Usage（在 .claude 目录下执行）:
  python skills/template-fill/scripts/extract_placeholders.py skills/template-fill/templates/current.docx
  python skills/template-fill/scripts/extract_placeholders.py skills/template-fill/templates/current.docx -o skills/template-fill/slots.yaml
  python skills/template-fill/scripts/extract_placeholders.py skills/template-fill/templates/current.docx --verbose
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

# 允许同目录导入 _placeholders 和 _template_common
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import yaml
except ImportError:
    print("[ERROR] 需要安装 pyyaml: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

try:
    from docx import Document
except ImportError:
    print("[ERROR] 需要安装 python-docx: pip install python-docx", file=sys.stderr)
    sys.exit(1)

from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

from _placeholders import extract_label, find_placeholders, iter_block_items
from _template_common import (
    EXIT_CORRUPTED_FILE,
    EXIT_FILE_NOT_FOUND,
    EXIT_SUCCESS,
    is_valid_docx,
)


def _make_fill_hint(label: str) -> str:
    """根据标签生成填充提示。"""
    return f"根据报告主题填写：{label}，需标注数据来源"


def _scan_paragraph(paragraph, location: dict, slots: list, counter: list) -> None:
    """扫描单个段落中的占位符。"""
    text = paragraph.text
    for match in find_placeholders(text):
        counter[0] += 1
        label = extract_label(match.raw, match.pattern_type)
        slots.append(
            {
                "id": f"slot_{counter[0]:03d}",
                "raw": match.raw,
                "label": label,
                "pattern_type": match.pattern_type,
                "location": location,
                "fill_hint": _make_fill_hint(label),
                "value": "",
                "source": "",
                "status": "pending",
            }
        )


def extract_from_docx(docx_path: Path, verbose: bool = False) -> dict:
    """从 docx 提取全部槽位（正文 + 表格 + 页眉 + 页脚）。"""
    doc = Document(str(docx_path))
    slots: list = []
    counter = [0]
    para_index = 0
    table_index = 0

    # ── 正文主体 ──
    for block in iter_block_items(doc):
        if isinstance(block, DocxParagraph):
            _scan_paragraph(
                block,
                {"type": "paragraph", "index": para_index},
                slots,
                counter,
            )
            para_index += 1
        else:
            # 表格
            _scan_table(block, table_index, doc, slots, counter)
            table_index += 1

    if verbose:
        print(f"[INFO] 正文: {para_index} 段落, {table_index} 表格", file=sys.stderr)

    # ── 页眉页脚 ──
    header_count = 0
    footer_count = 0
    for sec_idx, section in enumerate(doc.sections):
        # 页眉
        for header in (section.header, section.first_page_header):
            if header is not None and not header.is_linked_to_previous:
                for para in header.paragraphs:
                    _scan_paragraph(
                        para,
                        {"type": "header", "section": sec_idx, "index": header_count},
                        slots,
                        counter,
                    )
                    header_count += 1
        # 页脚
        for footer in (section.footer, section.first_page_footer):
            if footer is not None and not footer.is_linked_to_previous:
                for para in footer.paragraphs:
                    _scan_paragraph(
                        para,
                        {"type": "footer", "section": sec_idx, "index": footer_count},
                        slots,
                        counter,
                    )
                    footer_count += 1

    if verbose:
        if header_count:
            print(f"[INFO] 页眉: {header_count} 段落", file=sys.stderr)
        if footer_count:
            print(f"[INFO] 页脚: {footer_count} 段落", file=sys.stderr)

    return {
        "template_file": str(docx_path).replace("\\", "/"),
        "extracted_at": date.today().isoformat(),
        "slots": slots,
    }


def _scan_table(table, table_index: int, doc, slots: list, counter: list) -> None:
    """扫描单个表格中的所有单元格。"""
    for row_idx, row in enumerate(table.rows):
        for col_idx, cell in enumerate(row.cells):
            for cell_para_idx, paragraph in enumerate(cell.paragraphs):
                _scan_paragraph(
                    paragraph,
                    {
                        "type": "table",
                        "table_index": table_index,
                        "row": row_idx,
                        "col": col_idx,
                        "paragraph_index": cell_para_idx,
                    },
                    slots,
                    counter,
                )
            # 递归扫描嵌套表格
            for nested_table in cell.tables:
                # 使用独立索引空间，以父级 table_index 为前缀
                _scan_table(nested_table, f"{table_index}_{row_idx}_{col_idx}", doc, slots, counter)


def main() -> None:
    parser = argparse.ArgumentParser(description="从 docx 提取占位符槽位")
    parser.add_argument("docx", help="docx 模板路径")
    parser.add_argument(
        "-o",
        "--output",
        default="../workspace/state/slots.yaml",
        help="输出 slots.yaml 路径",
    )
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    args = parser.parse_args()

    docx_path = Path(args.docx)
    if not docx_path.exists():
        print(f"[ERROR] 文件不存在: {docx_path}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    if not is_valid_docx(docx_path):
        print(
            f"[ERROR] 文件不是有效的 docx（非 ZIP 格式或缺少 word/document.xml）: {docx_path}",
            file=sys.stderr,
        )
        sys.exit(EXIT_CORRUPTED_FILE)

    data = extract_from_docx(docx_path, verbose=args.verbose)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with open(out_path, "w", encoding="utf-8") as f:
        yaml.dump(
            data,
            f,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
        )

    count = len(data["slots"])
    print(f"[OK] 提取完成：{count} 个占位符 → {out_path}")
    for slot in data["slots"][:5]:
        loc_type = slot["location"].get("type", "?")
        print(f"     {slot['id']}: {slot['raw']} ({slot['label']}) [{loc_type}]")
    if count > 5:
        print(f"     ... 共 {count} 个")

    sys.exit(EXIT_SUCCESS)


if __name__ == "__main__":
    main()
