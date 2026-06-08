#!/usr/bin/env python3
"""
document-styles — 从 docx/pdf 参考文档自动提取文档画像。

输出 styles.md（结构化 YAML），供 convert_to_constraints.py 转换为应用约束。

用法:
  python skills/document-styles/scripts/extract_styles.py ../path/to/reference.docx
  python skills/document-styles/scripts/extract_styles.py ../path/to/reference.pdf --verbose
  python skills/document-styles/scripts/extract_styles.py ../path/to/reference.docx --output skills/document-styles/styles.md
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import date
from pathlib import Path

import yaml

from _style_common import (
    EXIT_CORRUPTED_FILE,
    EXIT_EMPTY_PROFILE,
    EXIT_FILE_NOT_FOUND,
    EXIT_INTERNAL_ERROR,
    EXIT_PASSWORD_PROTECTED,
    EXIT_SUCCESS,
    EXIT_UNSUPPORTED_FORMAT,
    SKILL_DIR,
    compute_paragraph_stats,
    compute_sentence_stats,
    find_claude_root,
    infer_industry_from_keywords,
    validate_styles_md,
)


# ── .docx 提取 ──────────────────────────────────────────────────────

def extract_docx(filepath: Path, verbose: bool = False) -> dict:
    """使用 python-docx 提取 .docx 画像。"""
    try:
        from docx import Document as DocxDocument
        from docx.shared import Pt, Emu
    except ImportError:
        print("[ERROR] 需要 python-docx: pip install python-docx", file=sys.stderr)
        sys.exit(EXIT_INTERNAL_ERROR)

    try:
        doc = DocxDocument(str(filepath))
    except Exception as e:
        msg = str(e).lower()
        if "password" in msg or "encrypted" in msg:
            print("[ERROR] 文档受密码保护，请先解锁后再运行提取。", file=sys.stderr)
            sys.exit(EXIT_PASSWORD_PROTECTED)
        print(f"[ERROR] 无法打开 .docx: {e}", file=sys.stderr)
        sys.exit(EXIT_CORRUPTED_FILE)

    visual_fonts: dict = {}
    heading_fonts: dict = {}
    body_font_size: str | None = None
    heading_sizes: dict[str, str] = {}
    margins: dict[str, str] = {}
    outline: list[dict] = []
    paragraphs_text: list[str] = []
    all_text_parts: list[str] = []
    tables_info: list[dict] = []
    list_count_ordered = 0
    list_count_unordered = 0
    image_count = 0
    metadata_matches: dict[str, str] = {}
    metadata_blocks: list[dict] = []
    has_exec_summary = False
    has_appendix = False
    has_toc = False
    primary_color: str | None = None
    secondary_color: str | None = None

    # ── 页边距 ──
    try:
        for section in doc.sections:
            margins = {
                "top": f"{section.top_margin / 914400:.2f}in" if section.top_margin else "unknown",
                "bottom": f"{section.bottom_margin / 914400:.2f}in" if section.bottom_margin else "unknown",
                "left": f"{section.left_margin / 914400:.2f}in" if section.left_margin else "unknown",
                "right": f"{section.right_margin / 914400:.2f}in" if section.right_margin else "unknown",
            }
            break  # first section only
    except Exception:
        pass

    # ── 遍历段落 ──
    for para in doc.paragraphs:
        style_name = para.style.name if para.style else ""
        text = para.text.strip()
        if not text:
            continue

        all_text_parts.append(text)
        paragraphs_text.append(text)

        # ══ 标题检测 ══
        if style_name.startswith("Heading") or style_name.startswith("heading"):
            try:
                level = int(style_name.replace("Heading", "").replace("heading", "").strip())
            except ValueError:
                level = 1
            entry: dict = {"level": level, "text": text}
            if outline:
                outline[-1].setdefault("subsections", [])
                if level == 1 or (level == 2 and not any(s.get("text") == text for s in outline[-1].get("subsections", []))):
                    if level == 1:
                        pass  # top-level
                    elif outline[-1]["level"] < level:
                        outline[-1].setdefault("subsections", []).append({"level": level, "text": text})
                    else:
                        outline.append(entry)
                else:
                    outline.append(entry)
            else:
                outline.append(entry)

            # 模块检测
            text_lower = text.lower()
            if "执行摘要" in text or "摘要" in text or "executive summary" in text_lower:
                has_exec_summary = True
            if "附录" in text or "appendix" in text_lower or "附件" in text:
                has_appendix = True
            if "目录" in text or "toc" in text_lower or "table of contents" in text_lower:
                has_toc = True

            # 标题字体
            for run in para.runs:
                font = run.font
                if font.name and font.name not in heading_fonts:
                    heading_fonts[f"H{level}"] = font.name
                if font.size:
                    heading_sizes[f"H{level}"] = f"{font.size.pt:.1f}pt"

        # ══ 正文样式（非标题） ══
        else:
            if not visual_fonts:
                for run in para.runs:
                    f = run.font
                    if f.name:
                        visual_fonts["primary"] = f.name
                    if f.size:
                        body_font_size = f"{f.size.pt:.1f}pt"
                    break

        # ══ 元信息匹配 ══
        from _style_common import METADATA_PATTERNS
        for field_name, pattern in METADATA_PATTERNS.items():
            m = pattern.search(text)
            if m and field_name not in metadata_matches:
                metadata_matches[field_name] = m.group(1).strip()
                metadata_blocks.append({"field": field_name, "value": m.group(1).strip()})

    # ── 表格统计 ──
    for table in doc.tables:
        rows = len(table.rows)
        cols = len(table.columns)
        has_merge = False
        merge_count = 0
        for row in table.rows:
            for cell in row.cells:
                if hasattr(cell, '_tc') and cell._tc is not None:
                    tc = cell._tc
                    if tc.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tcPr'
                                  '/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}gridSpan'):
                        has_merge = True
                        merge_count += 1
        tables_info.append({
            "rows": rows,
            "cols": cols,
            "has_merge_cells": has_merge,
            "merge_cell_count": merge_count,
        })

    # ── 列表检测（通过段落样式/编号） ──
    for para in doc.paragraphs:
        if not para.text.strip():
            continue
        if para.style and "list" in para.style.name.lower():
            if "bullet" in para.style.name.lower():
                list_count_unordered += 1
            else:
                list_count_ordered += 1
        elif para.paragraph_format.first_line_indent and para.paragraph_format.first_line_indent < 0:
            list_count_unordered += 1

    # ── 图片计数（粗略：通过 inlineShapes 和 drawings） ──
    try:
        for para in doc.paragraphs:
            image_count += len(para._element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing'))
            image_count += len(para._element.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pict'))
    except Exception:
        pass

    # ── 文档属性 ──
    doc_props: dict = {}
    try:
        core_props = doc.core_properties
        doc_props = {
            "author": core_props.author or "",
            "title": core_props.title or "",
            "created": str(core_props.created or "") if core_props.created else "",
            "modified": str(core_props.modified or "") if core_props.modified else "",
        }
    except Exception:
        pass

    # ── 配色（从文档主题色中尝试提取） ──
    try:
        theme = doc.part.package.part_related_by(
            'http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme'
        )
        from lxml import etree
        theme_xml = theme.blob
        root = etree.fromstring(theme_xml)
        ns = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
        for elem in root.iter():
            if elem.tag.endswith('}srgbClr'):
                val = elem.get('val')
                if val:
                    if primary_color is None:
                        primary_color = f"#{val}"
                    elif secondary_color is None:
                        secondary_color = f"#{val}"
    except Exception:
        pass

    # ── 全文分析 ──
    full_text = "\n".join(all_text_parts)
    sentence_stats = compute_sentence_stats(full_text)
    paragraph_stats = compute_paragraph_stats(paragraphs_text)
    industry_signals = infer_industry_from_keywords(full_text)

    # ── 分类表格类型 ──
    data_tables = sum(1 for t in tables_info if t["cols"] >= 3)
    comparison_tables = sum(1 for t in tables_info if t["cols"] == 2 and t["has_merge_cells"])
    total_tables = len(tables_info)

    # ── 组装 profile ──
    profile = {
        "profile_status": "generated",
        "source_document": filepath.name,
        "generated_at": date.today().isoformat(),
        "extraction_warnings": [],
        "document_profile": {
            "visual": {
                "fonts": {
                    "primary": visual_fonts.get("primary", ""),
                    "heading": heading_fonts.get("H1", heading_fonts.get("H2", "")),
                    "body": visual_fonts.get("primary", ""),
                },
                "sizes": {
                    "body": body_font_size or "",
                    **heading_sizes,
                },
                "colors": {
                    "primary": primary_color or "",
                    "secondary": secondary_color or "",
                },
                "margins": margins,
            },
            "structure": {
                "outline": outline,
                "has_executive_summary": has_exec_summary,
                "has_appendix": has_appendix,
                "has_toc": has_toc,
                "total_pages": 0,
            },
            "tone": {
                "sentence_stats": sentence_stats,
                "paragraph_stats": paragraph_stats,
            },
            "presentation": {
                "tables": {
                    "total": total_tables,
                    "types": {
                        "data": data_tables,
                        "comparison": comparison_tables,
                        "mixed": max(0, total_tables - data_tables - comparison_tables),
                    },
                },
                "lists": {
                    "total": list_count_ordered + list_count_unordered,
                    "ordered": list_count_ordered,
                    "unordered": list_count_unordered,
                },
                "images": {
                    "total": image_count,
                    "has_charts": image_count > 2,
                },
            },
            "metadata_blocks": metadata_blocks,
            "industry_signals": {
                "detected_keywords": list(set(
                    kw for s in industry_signals for kw in s["matched_keywords"]
                )),
                "detected_industries": [
                    {"industry": s["industry"], "score": s["score"]}
                    for s in industry_signals
                ],
            },
        },
    }

    # 空文档检测
    if not outline and not all_text_parts:
        profile["profile_status"] = "empty"
        profile["extraction_warnings"].append("文档内容为空或无可提取文本")

    # 验证
    warnings = validate_styles_md(profile)
    if warnings:
        profile["extraction_warnings"].extend(warnings)

    if verbose:
        print(f"[INFO] 提取完成: {total_tables} 个表格, "
              f"{sentence_stats['total_sentences']} 句, "
              f"{len(outline)} 个标题", file=sys.stderr)
        if profile["extraction_warnings"]:
            for w in profile["extraction_warnings"]:
                print(f"[WARN] {w}", file=sys.stderr)

    return profile


# ── .pdf 提取 ──────────────────────────────────────────────────────

def extract_pdf(filepath: Path, verbose: bool = False) -> dict:
    """使用 pdfplumber + pypdf 提取 .pdf 画像。"""
    try:
        import pdfplumber
    except ImportError:
        print("[ERROR] 需要 pdfplumber: pip install pdfplumber", file=sys.stderr)
        sys.exit(EXIT_INTERNAL_ERROR)

    try:
        import pypdf
    except ImportError:
        pypdf = None  # optional

    # ── 打开 ──
    try:
        pdf = pdfplumber.open(str(filepath))
    except Exception as e:
        msg = str(e).lower()
        if "password" in msg:
            print("[ERROR] 文档受密码保护", file=sys.stderr)
            sys.exit(EXIT_PASSWORD_PROTECTED)
        print(f"[ERROR] 无法打开 .pdf: {e}", file=sys.stderr)
        sys.exit(EXIT_CORRUPTED_FILE)

    pages = pdf.pages
    total_pages = len(pages)
    full_text_parts: list[str] = []
    paragraphs_text: list[str] = []
    outline: list[dict] = []
    tables_info: list[dict] = []
    image_count = 0
    metadata_matches: dict[str, str] = {}
    metadata_blocks: list[dict] = []
    has_exec_summary = False
    has_appendix = False
    has_toc = False
    fonts_seen: set[str] = set()
    font_sizes: dict[str, list[float]] = {}
    scanned_pdf = True

    # ── pypdf 元数据 ──
    pdf_metadata: dict = {}
    if pypdf:
        try:
            reader = pypdf.PdfReader(str(filepath))
            if reader.metadata:
                meta = reader.metadata
                pdf_metadata = {
                    "author": meta.author or "",
                    "title": meta.title or "",
                    "creator": meta.creator or "",
                    "producer": meta.producer or "",
                }
            # 字体检测（每页）
            for page_num, page in enumerate(reader.pages):
                try:
                    resources = page.get("/Resources", {})
                    if isinstance(resources, dict):
                        fonts = resources.get("/Font", {})
                        if isinstance(fonts, dict):
                            for fname, fobj in fonts.items():
                                if isinstance(fobj, dict):
                                    base = fobj.get("/BaseFont", "")
                                    if base:
                                        clean = base.split("+")[-1] if "+" in base else base
                                        fonts_seen.add(clean)
                except Exception:
                    pass
        except Exception:
            pass

    # ── 逐页提取文本 ──
    for page_num, page in enumerate(pages):
        text = page.extract_text() or ""
        if text.strip():
            scanned_pdf = False
            full_text_parts.append(text)
            paragraphs_text.append(text)

        # 表格检测
        try:
            pdf_tables = page.find_tables()
            for t in pdf_tables:
                rows = len(t.rows) if hasattr(t, 'rows') else 0
                cols = len(t.columns) if hasattr(t, 'columns') else 0
                if rows > 0 and cols > 0:
                    tables_info.append({"rows": rows, "cols": cols, "has_merge_cells": False})
        except Exception:
            pass

        # 字体检测（pdfplumber）
        try:
            for char in page.chars:
                fontname = char.get("fontname", "")
                size = char.get("size", 0)
                if fontname:
                    clean_fn = fontname.split("+")[-1] if "+" in fontname else fontname
                    fonts_seen.add(clean_fn)
                    font_sizes.setdefault(clean_fn, []).append(size)
        except Exception:
            pass

        if page_num > 200:
            break  # 防止超大文档

    pdf.close()

    # ── 扫描版 PDF 处理 ──
    if scanned_pdf or len(full_text_parts) < 5:
        profile = {
            "profile_status": "empty",
            "source_document": filepath.name,
            "generated_at": date.today().isoformat(),
            "extraction_warnings": [
                "PDF 无文本层（可能为扫描件），自动提取不可用",
                "请通过视觉检查手动补充文档画像，或使用 OCR 预处理",
            ],
            "document_profile": {
                "visual": {"fonts": {}, "sizes": {}, "colors": {}, "margins": {}},
                "structure": {"outline": [], "has_executive_summary": False,
                              "has_appendix": False, "has_toc": False,
                              "total_pages": total_pages},
                "tone": {},
                "presentation": {"tables": {"total": 0}, "lists": {"total": 0}, "images": {}},
                "metadata_blocks": [],
                "industry_signals": {
                    "detected_keywords": [],
                    "detected_industries": [],
                },
            },
        }
        if verbose:
            print("[WARN] 扫描版 PDF — 仅提取了页面数和元数据", file=sys.stderr)
        return profile

    # ── 标题启发式检测 ──
    full_text = "\n".join(full_text_parts)
    lines = full_text.split("\n")
    heading_pattern = re.compile(
        r"^[\s]*((?:第[一二三四五六七八九十\d]+[章节部篇]|"
        r"[一二三四五六七八九十]+[、\s\.]|"
        r"\d+[\.\、\s])\s*.+)"
    )
    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            continue
        # 粗字体/大字号启发式
        if heading_pattern.match(line_stripped):
            level = 1 if any(line_stripped.startswith(c) for c in "一二三四五六七八九十") else 2
            entry = {"level": level, "text": line_stripped[:60]}
            if outline:
                if level == 1:
                    outline.append(entry)
                elif outline[-1]["level"] == 1:
                    outline[-1].setdefault("subsections", []).append(entry)
                else:
                    outline.append(entry)
            else:
                outline.append(entry)

            text_lower = line_stripped.lower()
            if "执行摘要" in line_stripped or "摘要" in line_stripped:
                has_exec_summary = True
            if "附录" in line_stripped or "appendix" in text_lower:
                has_appendix = True
            if "目录" in line_stripped:
                has_toc = True

    # ── 元信息 ──
    from _style_common import METADATA_PATTERNS
    for field_name, pattern in METADATA_PATTERNS.items():
        m = pattern.search(full_text)
        if m and field_name not in metadata_matches:
            metadata_matches[field_name] = m.group(1).strip()
            metadata_blocks.append({"field": field_name, "value": m.group(1).strip()})

    # ── 统计 ──
    sentence_stats = compute_sentence_stats(full_text)
    para_stats = compute_paragraph_stats(paragraphs_text)
    industry_signals = infer_industry_from_keywords(full_text)

    # ── 字体排序 ──
    sorted_fonts = sorted(fonts_seen)
    primary_font = sorted_fonts[0] if sorted_fonts else ""
    heading_font = sorted_fonts[1] if len(sorted_fonts) > 1 else primary_font

    # ── 组装 ──
    profile = {
        "profile_status": "generated",
        "source_document": filepath.name,
        "generated_at": date.today().isoformat(),
        "extraction_warnings": [],
        "document_profile": {
            "visual": {
                "fonts": {
                    "primary": primary_font,
                    "heading": heading_font,
                    "body": primary_font,
                },
                "sizes": {},
                "colors": {},
                "margins": {},
            },
            "structure": {
                "outline": outline,
                "has_executive_summary": has_exec_summary,
                "has_appendix": has_appendix,
                "has_toc": has_toc,
                "total_pages": total_pages,
            },
            "tone": {
                "sentence_stats": sentence_stats,
                "paragraph_stats": para_stats,
            },
            "presentation": {
                "tables": {
                    "total": len(tables_info),
                    "types": {
                        "data": sum(1 for t in tables_info if t["cols"] >= 3),
                        "comparison": sum(1 for t in tables_info if t["cols"] <= 2),
                        "mixed": 0,
                    },
                },
                "lists": {"total": 0, "ordered": 0, "unordered": 0},
                "images": {"total": 0, "has_charts": False},
            },
            "metadata_blocks": metadata_blocks,
            "industry_signals": {
                "detected_keywords": list(set(
                    kw for s in industry_signals for kw in s["matched_keywords"]
                )),
                "detected_industries": [
                    {"industry": s["industry"], "score": s["score"]}
                    for s in industry_signals
                ],
            },
        },
    }

    if not outline:
        profile["extraction_warnings"].append("PDF 标题检测未产生有效大纲 — 可能需要人工补充")

    if verbose:
        print(f"[INFO] PDF 提取完成: {total_pages} 页, "
              f"{sentence_stats['total_sentences']} 句, "
              f"{len(tables_info)} 个表格", file=sys.stderr)
        if profile["extraction_warnings"]:
            for w in profile["extraction_warnings"]:
                print(f"[WARN] {w}", file=sys.stderr)

    return profile


# ── 主入口 ──────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="从 docx/pdf 参考文档提取文档画像 -> styles.md",
    )
    parser.add_argument("input", help="参考文档路径 (.docx / .pdf)")
    parser.add_argument(
        "-o", "--output",
        default=str(SKILL_DIR / "styles.md"),
        help="输出 styles.md 路径 (默认: skills/document-styles/styles.md)",
    )
    parser.add_argument("--verbose", action="store_true", help="详细输出")
    parser.add_argument(
        "--report-id",
        default="",
        help="若提供，生成 workspace/state/<report_id>/pandoc-reference.docx",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] 文件不存在: {input_path}", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    ext = input_path.suffix.lower()
    if ext == ".docx":
        profile = extract_docx(input_path, verbose=args.verbose)
        profile["source_file"] = str(input_path.resolve())
    elif ext == ".pdf":
        profile = extract_pdf(input_path, verbose=args.verbose)
    else:
        print(f"[ERROR] 不支持的文件格式: {ext}（仅支持 .docx / .pdf）", file=sys.stderr)
        sys.exit(EXIT_UNSUPPORTED_FORMAT)

    # 写入输出
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("# 文档画像定义\n")
        f.write("# 由 extract_styles.py 自动生成。\n")
        f.write(f"# 来源: {args.input}\n")
        f.write("#\n")
        f.write("# 自动提取的字段: visual, structure.outline, tone.sentence_stats, tone.paragraph_stats\n")
        f.write("#               presentation, metadata_blocks, industry_signals.detected_keywords\n")
        f.write("# 需要 AI 判断后填充: tone.ai_judgment, industry_signals.ai_judgment,\n")
        f.write("#                    presentation.preferred_chart_types\n")
        f.write("---\n")
        yaml.dump(
            profile,
            f,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
            indent=2,
            width=120,
        )

    # docx：生成 Pandoc reference-doc（供 document-export Word 导出）
    if ext == ".docx" and args.report_id.strip():
        from build_reference_doc import build_reference_doc

        ws_root = find_claude_root().parent
        ref_out = ws_root / "workspace" / "state" / args.report_id.strip() / "pandoc-reference.docx"
        if build_reference_doc(input_path, ref_out, verbose=args.verbose):
            profile["export"] = {
                "pandoc_reference_docx": f"state/{args.report_id.strip()}/pandoc-reference.docx",
            }

    is_valid = profile["profile_status"] == "generated"
    status = "✅ 有效画像" if is_valid else "⚠️  空画像（需人工补充）"
    print(f"\n[OK] {status}")
    print(f"     输出: {output_path.resolve()}")
    if profile["extraction_warnings"]:
        print(f"     警告 ({len(profile['extraction_warnings'])}):")
        for w in profile["extraction_warnings"]:
            print(f"       - {w}")

    sys.exit(EXIT_SUCCESS if is_valid else EXIT_EMPTY_PROFILE)


if __name__ == "__main__":
    main()
