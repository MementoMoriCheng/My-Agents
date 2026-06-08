"""
按 slots.yaml 将占位符填充写回 docx。

支持 --dry-run 预览模式。

Usage（在 .claude 目录下执行）:
  python skills/template-fill/scripts/fill_template.py \
    --template skills/template-fill/templates/current.docx \
    --slots ../workspace/state/slots.yaml \
    -o ../reports/xxx_filled_20260525.docx \
    --audit ../reports/xxx_slots_20260525.yaml

  # 预览模式（不修改文档）
  python skills/template-fill/scripts/fill_template.py \
    --template skills/template-fill/templates/current.docx \
    --slots ../workspace/state/slots.yaml \
    -o ../reports/xxx_filled_20260525.docx \
    --dry-run
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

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

from _placeholders import replace_in_paragraph
from _template_common import (
    EXIT_CORRUPTED_FILE,
    EXIT_FILE_NOT_FOUND,
    EXIT_INTERNAL_ERROR,
    EXIT_SUCCESS,
    SKIP_STATUSES,
    normalize_final_output_path,
    normalize_path,
    root_reports_dir,
    validate_slots_data,
)

SCRIPT_DIR = Path(__file__).resolve().parent


def _get_paragraph(doc: Document, location: dict):
    """根据 location 定位段落对象。"""
    loc_type = location.get("type")

    if loc_type == "paragraph":
        idx = location["index"]
        return doc.paragraphs[idx] if idx < len(doc.paragraphs) else None

    if loc_type == "table":
        t_idx = location["table_index"]
        row = location["row"]
        col = location["col"]
        p_idx = location.get("paragraph_index", 0)
        if t_idx < len(doc.tables):
            table = doc.tables[t_idx]
            if row < len(table.rows) and col < len(table.rows[row].cells):
                cell = table.rows[row].cells[col]
                return cell.paragraphs[p_idx] if p_idx < len(cell.paragraphs) else None
        return None

    if loc_type == "header":
        return _get_header_footer_paragraph(doc, location, is_header=True)

    if loc_type == "footer":
        return _get_header_footer_paragraph(doc, location, is_header=False)

    return None


def _get_header_footer_paragraph(doc: Document, location: dict, is_header: bool) -> object | None:
    """定位页眉或页脚中的段落。"""
    sec_idx = location.get("section", 0)
    para_idx = location.get("index", 0)
    if sec_idx >= len(doc.sections):
        return None
    section = doc.sections[sec_idx]
    source = section.header if is_header else section.footer
    if source is None:
        return None
    paras = [p for p in source.paragraphs if p.text.strip()]
    return paras[para_idx] if para_idx < len(paras) else None


def _validate_template_match(template_path: Path, data: dict) -> None:
    """确认 slots.yaml 来自当前模板。"""
    recorded = data.get("template_file")
    if not recorded:
        raise RuntimeError("slots.yaml 缺少 template_file，无法确认对应模板")

    expected_name = template_path.name.lower()
    if Path(recorded).name.lower() != expected_name:
        raise RuntimeError(
            f"slots.yaml 对应模板不匹配: {recorded} != {template_path}"
        )


def fill_template(
    template_path: Path, slots_path: Path, output_path: Path, dry_run: bool = False
) -> dict:
    """填充模板并返回统计信息。"""
    if not template_path.exists():
        print(f"[ERROR] 模板不存在: {template_path}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)
    if not slots_path.exists():
        print(f"[ERROR] slots 文件不存在: {slots_path}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    with open(slots_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    slots = data.get("slots", [])
    _validate_template_match(template_path, data)

    # 统一校验所有槽位状态
    slot_errors = validate_slots_data(data)
    if slot_errors:
        print("[ERROR] 存在未完成或无内容槽位，已阻止生成:", file=sys.stderr)
        for err in slot_errors:
            print(f"       - {err}", file=sys.stderr)
        sys.exit(EXIT_INTERNAL_ERROR)

    if dry_run:
        return _dry_run_check(template_path, slots)

    # 正式填充
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template_path, output_path)
    doc = Document(str(output_path))

    stats = {"filled": 0, "skipped": 0, "failed": 0}

    for slot in slots:
        status = slot.get("status", "pending")
        raw = slot.get("raw", "")
        value = slot.get("value", "")

        if status in SKIP_STATUSES:
            stats["skipped"] += 1
            continue

        paragraph = _get_paragraph(doc, slot.get("location", {}))
        if paragraph is None:
            print(f"[WARN] 段落未找到: {slot['id']} ({slot.get('raw', '')})", file=sys.stderr)
            stats["failed"] += 1
            continue

        if replace_in_paragraph(paragraph, raw, value):
            stats["filled"] += 1
        else:
            stats["failed"] += 1

    doc.save(str(output_path))
    return stats


def _dry_run_check(template_path: Path, slots: list) -> dict:
    """预览模式：检查所有槽位位置是否可定位，不修改文档。"""
    doc = Document(str(template_path))
    print("\n[Dry-Run] 槽位位置检查:")
    ok = 0
    missing = 0
    for slot in slots:
        status = slot.get("status", "pending")
        if status in SKIP_STATUSES:
            continue
        para = _get_paragraph(doc, slot.get("location", {}))
        if para is None:
            print(f"  ❌ {slot['id']}: {slot.get('raw', '')} — 段落未找到")
            missing += 1
        else:
            print(f"  ✅ {slot['id']}: {slot.get('raw', '')} → 可定位")
            ok += 1
    print(f"\n[Dry-Run] 结果: {ok} 可填充, {missing} 定位失败")
    return {"filled": 0, "skipped": 0, "failed": missing}


def main() -> None:
    parser = argparse.ArgumentParser(description="按 slots.yaml 填充 docx 模板")
    parser.add_argument("--template", required=True, help="docx 模板路径")
    parser.add_argument("--slots", required=True, help="slots.yaml 路径")
    parser.add_argument("-o", "--output", required=True, help="输出 docx 路径")
    parser.add_argument("--audit", default=None, help="复制 slots.yaml 审计副本到指定路径")
    parser.add_argument("--dry-run", action="store_true", help="预览模式：检查槽位位置但不修改文档")
    args = parser.parse_args()

    template_path = Path(args.template)
    slots_path = Path(args.slots)
    reports_dir = root_reports_dir()
    reports_dir.mkdir(parents=True, exist_ok=True)
    output_path = normalize_final_output_path(Path(args.output), "filled docx")

    stats = fill_template(template_path, slots_path, output_path, dry_run=args.dry_run)

    if not args.dry_run:
        if args.audit:
            audit_path = normalize_final_output_path(Path(args.audit), "slots 审计副本")
            audit_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(slots_path, audit_path)
            print(f"[OK] 审计副本 → {audit_path}")

        print(f"[OK] 填充完成 → {output_path}")
        print(f"     成功: {stats['filled']}, 跳过: {stats['skipped']}, 失败: {stats['failed']}")

    if stats["failed"] > 0:
        sys.exit(1)

    sys.exit(EXIT_SUCCESS)


if __name__ == "__main__":
    main()
