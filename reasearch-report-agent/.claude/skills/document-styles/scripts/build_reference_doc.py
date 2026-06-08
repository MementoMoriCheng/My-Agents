#!/usr/bin/env python3
"""
document-styles — 从用户参考 docx 生成 Pandoc --reference-doc 用的 Word 样式母版。

优先：Pandoc 默认 reference.docx + 从参考文档合并字体/标题/页边距。
回退：清空参考文档正文，保留原样式定义作为 reference-doc。

用法:
  python skills/document-styles/scripts/build_reference_doc.py <参考.docx> -o ../workspace/state/<report_id>/pandoc-reference.docx
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from _style_common import SKILL_DIR, find_claude_root

# Pandoc 参考文档中常见段落样式名
PANDOC_PARAGRAPH_STYLES = (
    "Normal",
    "Body Text",
    "First Paragraph",
    "Compact",
    "Title",
    "Subtitle",
    "Author",
    "Date",
    "Abstract",
    "AbstractTitle",
    "Heading 1",
    "Heading 2",
    "Heading 3",
    "Heading 4",
    "Heading 5",
    "Heading 6",
)


def workspace_root() -> Path:
    """项目根目录（含 workspace/）。"""
    return find_claude_root().parent


def map_style_name_to_pandoc(style_name: str) -> str | None:
    """将 Word 样式名映射到 Pandoc reference-doc 使用的样式名。"""
    if not style_name:
        return None
    raw = style_name.strip()
    lower = re.sub(r"\s+", " ", raw.lower())

    if lower in ("normal", "body text", "正文", "body", "compact", "first paragraph"):
        return "Normal"
    if lower in ("title", "文档标题", "主标题"):
        return "Title"
    if lower in ("subtitle", "副标题"):
        return "Subtitle"

    for i in range(1, 7):
        variants = (
            f"heading {i}",
            f"heading{i}",
            f"标题 {i}",
            f"标题{i}",
            f"h{i}",
            f"一级标题" if i == 1 else None,
            f"二级标题" if i == 2 else None,
            f"三级标题" if i == 3 else None,
        )
        for v in variants:
            if v and (lower == v or lower.replace(" ", "") == v.replace(" ", "")):
                return f"Heading {i}"

    if lower.startswith("heading"):
        m = re.search(r"(\d)", lower)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 6:
                return f"Heading {n}"
    if raw.startswith("标题"):
        m = re.search(r"(\d)", raw)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 6:
                return f"Heading {n}"

    return None


def _run_font_spec(run) -> dict[str, Any]:
    """从 run 提取字体规格。"""
    spec: dict[str, Any] = {}
    if run is None:
        return spec
    font = run.font
    if font.name:
        spec["name"] = font.name
    if font.size is not None and font.size.pt:
        spec["size_pt"] = float(font.size.pt)
    if font.bold is not None:
        spec["bold"] = bool(font.bold)
    if font.italic is not None:
        spec["italic"] = bool(font.italic)
    if font.color and font.color.rgb:
        spec["color_rgb"] = str(font.color.rgb)
    return spec


def _merge_spec(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """合并字体规格，extra 中非空字段覆盖 base。"""
    out = deepcopy(base)
    for k, v in extra.items():
        if v is not None and v != "":
            out[k] = v
    return out


def sample_pandoc_style_specs(source_path: Path) -> dict[str, dict[str, Any]]:
    """从参考 docx 段落采样各 Pandoc 样式对应的字体规格。"""
    from docx import Document

    doc = Document(str(source_path))
    specs: dict[str, dict[str, Any]] = {}

    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if not text:
            continue
        style_name = para.style.name if para.style else ""
        pandoc_key = map_style_name_to_pandoc(style_name)
        if not pandoc_key or pandoc_key in specs:
            continue
        run = para.runs[0] if para.runs else None
        if run is None and para.style:
            # 无 run 时尝试样式级字体
            try:
                sf = para.style.font
                fake_run = type("R", (), {"font": sf})()
                spec = _run_font_spec(fake_run)
            except Exception:
                spec = {}
        else:
            spec = _run_font_spec(run)
        if spec:
            specs[pandoc_key] = spec

    # styles.md 中 H1/H2 字号补全（段落未覆盖时）
    return specs


def _set_east_asia_font(style, name: str) -> None:
    """设置东亚字体（中文正文常用）。"""
    try:
        from docx.oxml.ns import qn

        el = style.element
        rpr = el.get_or_add_rPr()
        rfonts = rpr.rFonts
        if rfonts is None:
            rfonts = rpr._add_rFonts()
        rfonts.set(qn("w:eastAsia"), name)
        rfonts.set(qn("w:ascii"), name)
        rfonts.set(qn("w:hAnsi"), name)
    except Exception:
        pass


def apply_font_spec_to_style(style, spec: dict[str, Any]) -> None:
    """将字体规格写入 docx 样式对象。"""
    from docx.shared import Pt, RGBColor

    font = style.font
    name = spec.get("name")
    if name:
        font.name = name
        _set_east_asia_font(style, name)
    if spec.get("size_pt"):
        font.size = Pt(spec["size_pt"])
    if "bold" in spec:
        font.bold = spec["bold"]
    if "italic" in spec:
        font.italic = spec["italic"]
    if spec.get("color_rgb"):
        try:
            font.color.rgb = RGBColor.from_string(spec["color_rgb"])
        except (ValueError, AttributeError):
            pass


def copy_section_margins(source_path: Path, target_doc) -> None:
    """将参考文档首页边距复制到目标文档各节。"""
    from docx import Document

    src = Document(str(source_path))
    if not src.sections or not target_doc.sections:
        return
    s0 = src.sections[0]
    for sec in target_doc.sections:
        for attr in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
            val = getattr(s0, attr, None)
            if val is not None:
                setattr(sec, attr, val)


def fetch_pandoc_default_reference(dest: Path) -> bool:
    """导出 Pandoc 内置 reference.docx。"""
    pandoc = shutil.which("pandoc")
    if not pandoc:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [pandoc, "-o", str(dest), "--print-default-data-file", "reference.docx"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0


def apply_specs_to_reference(reference_path: Path, specs: dict[str, dict[str, Any]]) -> None:
    """把采样规格写入 reference-doc 中的段落样式。"""
    from docx import Document

    doc = Document(str(reference_path))
    for style_name in PANDOC_PARAGRAPH_STYLES:
        spec = specs.get(style_name)
        if not spec:
            continue
        try:
            style = doc.styles[style_name]
        except KeyError:
            continue
        apply_font_spec_to_style(style, spec)

    # Normal 无采样时，用正文或 Heading 字体兜底
    if "Normal" not in specs:
        fallback = specs.get("Body Text") or specs.get("Heading 1")
        if fallback:
            try:
                apply_font_spec_to_style(doc.styles["Normal"], fallback)
            except KeyError:
                pass

    doc.save(str(reference_path))


def build_from_stripped_source(source_path: Path, output_path: Path) -> bool:
    """无 Pandoc 时：保留参考文档样式，仅保留空段落。"""
    from docx import Document

    doc = Document(str(source_path))
    body = doc.element.body
    for child in list(body):
        tag = child.tag or ""
        if tag.endswith("}p") or tag.endswith("}tbl"):
            body.remove(child)
    doc.add_paragraph("", style="Normal")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return True


def build_reference_doc(source_path: Path, output_path: Path, *, verbose: bool = False) -> bool:
    """
    从参考 docx 生成 Pandoc reference-doc。
    成功返回 True。
    """
    if not source_path.is_file():
        print(f"[ERROR] 参考文件不存在: {source_path}", file=sys.stderr)
        return False
    if source_path.suffix.lower() != ".docx":
        print("[ERROR] 仅支持 .docx 生成 reference-doc", file=sys.stderr)
        return False

    specs = sample_pandoc_style_specs(source_path)
    if verbose:
        print(f"[INFO] 采样到 {len(specs)} 种 Pandoc 样式: {', '.join(sorted(specs))}")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        default_ref = Path(tmp) / "pandoc-default-reference.docx"
        if fetch_pandoc_default_reference(default_ref):
            shutil.copy2(default_ref, output_path)
            apply_specs_to_reference(output_path, specs)
            from docx import Document

            doc = Document(str(output_path))
            copy_section_margins(source_path, doc)
            doc.save(str(output_path))
            if verbose:
                print("[INFO] 基于 Pandoc 默认 reference-doc 合并样式", file=sys.stderr)
        else:
            print(
                "[WARN] Pandoc 不可用，使用「清空正文保留样式」回退生成 reference-doc",
                file=sys.stderr,
            )
            build_from_stripped_source(source_path, output_path)

    print(f"[OK] reference-doc: {output_path.resolve()}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="从参考 docx 生成 Pandoc reference-doc")
    parser.add_argument("source", help="用户上传的参考 .docx")
    parser.add_argument(
        "-o",
        "--output",
        required=True,
        help="输出路径，如 workspace/state/<report_id>/pandoc-reference.docx",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    source = Path(args.source)
    output = Path(args.output)
    if not output.is_absolute():
        # 相对路径默认相对项目根
        output = workspace_root() / output

    ok = build_reference_doc(source, output, verbose=args.verbose)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
