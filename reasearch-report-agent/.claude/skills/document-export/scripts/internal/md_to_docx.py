"""
Document Export — Markdown 转 Word（Pandoc 优先，python-docx 回退）。

Usage:
  python skills/document-export/scripts/md_to_docx.py input.md output.docx
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import uuid
from html.parser import HTMLParser
from io import StringIO
from pathlib import Path

try:
    import markdown
except ImportError:
    markdown = None  # type: ignore

from .docx_fallback_styles import DocxFallbackTheme, load_docx_fallback_theme


class _SimpleHTMLCollector(HTMLParser):
    """简易 HTML 解析，收集块级与行内元素用于 docx 回退。"""

    def __init__(self):
        super().__init__()
        self.blocks: list = []
        self._current_tag: str | None = None
        self._buffer = StringIO()
        self._list_items: list[str] = []
        self._in_li = False
        self._table_rows: list[list[str]] = []
        self._current_row: list[str] = []
        self._in_cell = False
        self._cell_buf = StringIO()
        self._in_blockquote = False
        self._in_strong = False
        self._in_em = False
        self._in_code = False
        self._in_link = False
        self._link_href = ""
        self._inline_buffer = StringIO()
        self._in_pre = False  # code block tracking
        self._pre_buffer = StringIO()

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag in ("h1", "h2", "h3", "h4", "p"):
            self._flush_list()
            self._flush_table()
            self._flush_inline()
            self._current_tag = tag
            self._buffer = StringIO()
        elif tag in ("ul", "ol"):
            self._flush_table()
            self._flush_inline()
            self._list_items = []
        elif tag == "li":
            self._in_li = True
            self._buffer = StringIO()
        elif tag == "table":
            self._flush_list()
            self._flush_inline()
            self._table_rows = []
        elif tag == "tr":
            self._current_row = []
        elif tag in ("td", "th"):
            self._in_cell = True
            self._cell_buf = StringIO()
        elif tag == "br":
            if self._in_cell:
                self._cell_buf.write("\n")
            elif self._in_li or self._current_tag:
                self._buffer.write("\n")
        elif tag == "img":
            self._flush_list()
            self._flush_table()
            self._flush_inline()
            src = attrs_dict.get("src", "").strip()
            alt = attrs_dict.get("alt", "").strip()
            if src:
                self.blocks.append(("img", {"src": src, "alt": alt}))
        elif tag == "blockquote":
            self._flush_list()
            self._flush_table()
            self._in_blockquote = True
            self._current_tag = "blockquote"
            self._buffer = StringIO()
        elif tag in ("strong", "b"):
            self._in_strong = True
        elif tag in ("em", "i"):
            self._in_em = True
        elif tag == "code":
            self._in_code = True
        elif tag in ("pre",):
            self._flush_inline()
            self._in_pre = True
            self._pre_buffer = StringIO()
        elif tag == "a":
            self._in_link = True
            self._link_href = attrs_dict.get("href", "")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "p") and self._current_tag == tag:
            text = self._buffer.getvalue().strip()
            if text:
                self.blocks.append((tag, text))
            self._current_tag = None
        elif tag == "pre":
            code_text = self._pre_buffer.getvalue().strip()
            if code_text:
                self.blocks.append(("code", code_text))
            self._in_pre = False
        elif tag == "blockquote" and self._in_blockquote:
            text = self._buffer.getvalue().strip()
            if text:
                self.blocks.append(("blockquote", text))
            self._in_blockquote = False
            self._current_tag = None
        elif tag == "li" and self._in_li:
            self._list_items.append(self._buffer.getvalue().strip())
            self._in_li = False
        elif tag in ("ul", "ol"):
            self._flush_list()
        elif tag in ("td", "th") and self._in_cell:
            self._current_row.append(self._cell_buf.getvalue().strip())
            self._in_cell = False
        elif tag == "tr":
            if self._current_row:
                self._table_rows.append(self._current_row)
                self._current_row = []
        elif tag == "table":
            self._flush_table()
        elif tag in ("strong", "b"):
            self._in_strong = False
        elif tag in ("em", "i"):
            self._in_em = False
        elif tag == "code":
            self._in_code = False
        elif tag == "a":
            self._in_link = False

    def handle_data(self, data):
        if self._in_pre:
            self._pre_buffer.write(data)
        elif self._in_cell:
            self._cell_buf.write(data)
        elif self._in_li or self._current_tag:
            self._buffer.write(data)

    def _flush_list(self):
        if self._list_items:
            self.blocks.append(("ul", list(self._list_items)))
            self._list_items = []

    def _flush_table(self):
        if self._table_rows:
            self.blocks.append(("table", list(self._table_rows)))
            self._table_rows = []

    def _flush_inline(self):
        if self._inline_buffer.tell() > 0:
            self._inline_buffer = StringIO()

    def close(self):
        super().close()
        self._flush_list()
        self._flush_table()


def convert_md_to_docx_pandoc(
    md_path: Path,
    docx_path: Path,
    reference_doc: Path | None = None,
) -> bool:
    """使用 Pandoc 转换，成功返回 True。"""
    pandoc = shutil.which("pandoc")
    if not pandoc:
        return False

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    # 图片路径相对 rendered.md 所在目录（如 reports/_assets/），须告知 Pandoc 资源根目录
    resource_path = str(md_path.parent.resolve())
    cmd = [
        pandoc,
        str(md_path),
        "-o",
        str(docx_path),
        "--from",
        "gfm",
        "--standalone",
        "--resource-path",
        resource_path,
    ]
    if reference_doc and reference_doc.is_file():
        cmd.extend(["--reference-doc", str(reference_doc.resolve())])
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Pandoc 失败: {result.stderr.strip()}")
    return True


def _apply_font(run, tag: str, theme: DocxFallbackTheme) -> None:
    """为 run 设置字体、字号、颜色（来自动态主题）。"""
    from docx.shared import Pt, RGBColor

    family = theme.font_family
    run.font.name = family
    try:
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.makeelement(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts",
            {"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia": family},
        )
        rpr.insert(0, rfonts)
    except Exception:
        pass
    run.font.size = Pt(theme.size_pt(tag))
    try:
        run.font.color.rgb = RGBColor.from_string(theme.color_hex(tag))
    except Exception:
        pass


def _set_paragraph_spacing(para) -> None:
    """设置段落间距。"""
    from docx.shared import Pt

    pf = para.paragraph_format
    pf.space_before = Pt(2)
    pf.space_after = Pt(2)
    pf.line_spacing = 1.5


def convert_md_to_docx_python(
    md_path: Path,
    docx_path: Path,
    md_text: str | None = None,
    *,
    fallback_theme: DocxFallbackTheme | None = None,
) -> None:
    """python-docx 回退：样式由 fallback_theme 动态提供（默认可从 reference-doc / styles.md 加载）。"""
    theme = fallback_theme or DocxFallbackTheme()
    try:
        from docx import Document
        from docx.shared import Inches, Pt
    except ImportError as e:
        raise RuntimeError("需要安装 python-docx: pip install python-docx") from e

    if markdown is None:
        raise RuntimeError("需要安装 markdown: pip install markdown")

    if md_text is None:
        md_text = md_path.read_text(encoding="utf-8")

    html = markdown.markdown(md_text, extensions=["tables", "fenced_code", "nl2br"])
    parser = _SimpleHTMLCollector()
    parser.feed(html)
    parser.close()

    doc = Document()

    for block_type, content in parser.blocks:
        if block_type == "h1":
            h = doc.add_heading(level=1)
            run = h.add_run(content)
            _apply_font(run, "h1", theme)
            sb, sa = theme.heading_margins("h1")
            h.paragraph_format.space_before = Pt(sb)
            h.paragraph_format.space_after = Pt(sa)
        elif block_type == "h2":
            h = doc.add_heading(level=2)
            run = h.add_run(content)
            _apply_font(run, "h2", theme)
            sb, sa = theme.heading_margins("h2")
            h.paragraph_format.space_before = Pt(sb)
            h.paragraph_format.space_after = Pt(sa)
        elif block_type == "h3":
            h = doc.add_heading(level=3)
            run = h.add_run(content)
            _apply_font(run, "h3", theme)
            sb, sa = theme.heading_margins("h3")
            h.paragraph_format.space_before = Pt(sb)
            h.paragraph_format.space_after = Pt(sa)
        elif block_type == "h4":
            h = doc.add_heading(level=4)
            run = h.add_run(content)
            _apply_font(run, "h4", theme)
            sb, sa = theme.heading_margins("h4")
            h.paragraph_format.space_before = Pt(sb)
            h.paragraph_format.space_after = Pt(sa)
        elif block_type == "p":
            p = doc.add_paragraph()
            run = p.add_run(content)
            _apply_font(run, "p", theme)
            _set_paragraph_spacing(p)
        elif block_type == "blockquote":
            p = doc.add_paragraph()
            run = p.add_run(content)
            _apply_font(run, "blockquote", theme)
            run.font.italic = True
            pf = p.paragraph_format
            pf.left_indent = Inches(0.4)
            pf.space_before = Pt(4)
            pf.space_after = Pt(4)
        elif block_type == "code":
            p = doc.add_paragraph()
            run = p.add_run(content)
            run.font.name = theme.code_font
            run.font.size = Pt(9)
            from docx.shared import RGBColor
            run.font.color.rgb = RGBColor(0x2c, 0x3e, 0x50)
            pf = p.paragraph_format
            pf.left_indent = Inches(0.3)
            pf.space_before = Pt(4)
            pf.space_after = Pt(4)
            # 灰色背景通过 shading 实现
            from docx.oxml.ns import qn
            shading = run._element.get_or_add_rPr().makeelement(
                qn("w:shd"), {"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val": "clear",
                             "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}color": "auto",
                             "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}fill": "f0f0f0"}
            )
            run._element.get_or_add_rPr().append(shading)
        elif block_type == "ul":
            for item in content:
                p = doc.add_paragraph(style="List Bullet")
                p.clear()
                run = p.add_run(item)
                _apply_font(run, "p", theme)
        elif block_type == "table":
            if not content:
                continue
            cols = max(len(row) for row in content)
            table = doc.add_table(rows=len(content), cols=cols)
            table.style = "Table Grid"
            for ri, row in enumerate(content):
                for ci, cell in enumerate(row):
                    cell_para = table.rows[ri].cells[ci].paragraphs[0]
                    cell_para.clear()
                    run = cell_para.add_run(cell)
                    run.font.name = theme.font_family
                    run.font.size = Pt(max(theme.size_pt("p") - 1.0, 9.0))
        elif block_type == "img":
            src = content.get("src", "")
            alt = content.get("alt", "图表")
            if src.startswith(("http://", "https://")):
                p = doc.add_paragraph()
                run = p.add_run(f"[图片未嵌入：{alt}，远程图片 {src}]")
                _apply_font(run, "p", theme)
                continue
            image_path = Path(src)
            if not image_path.is_absolute():
                image_path = md_path.parent / image_path
            if image_path.exists():
                try:
                    doc.add_picture(str(image_path), width=Inches(6))
                    if alt:
                        p = doc.add_paragraph()
                        run = p.add_run(alt)
                        run.font.name = theme.font_family
                        run.font.size = Pt(9)
                        p.alignment = 1  # 居中
                except Exception as exc:
                    p = doc.add_paragraph()
                    run = p.add_run(f"[图片插入失败：{alt}，{exc}]")
                    _apply_font(run, "p", theme)
            else:
                p = doc.add_paragraph()
                run = p.add_run(f"[图片不存在：{alt}，{src}]")
                _apply_font(run, "p", theme)

    # 若无解析块，整篇作为段落
    if not parser.blocks:
        for para in re.split(r"\n\n+", md_text):
            text = para.strip()
            if text:
                p = doc.add_paragraph()
                run = p.add_run(text)
                _apply_font(run, "p", theme)

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


def convert_md_to_docx(
    md_path: Path,
    docx_path: Path,
    md_text: str | None = None,
    reference_doc: Path | None = None,
    fallback_theme: DocxFallbackTheme | None = None,
    claude_root: Path | None = None,
) -> str:
    """
    转换 Markdown 为 docx。
    返回使用的引擎: pandoc | python
    """
    if md_text is not None:
        # 使用 UUID 防并行导出碰撞
        tmp = md_path.parent / f"_export_tmp_{uuid.uuid4().hex[:8]}.md"
        tmp.write_text(md_text, encoding="utf-8")
        try:
            return convert_md_to_docx(
                md_path=tmp,
                docx_path=docx_path,
                md_text=None,
                reference_doc=reference_doc,
                fallback_theme=fallback_theme,
                claude_root=claude_root,
            )
        finally:
            tmp.unlink(missing_ok=True)

    # 检测未渲染的 Mermaid 块
    raw_text = md_path.read_text(encoding="utf-8")
    if re.search(r"```mermaid", raw_text, re.IGNORECASE):
        print(
            "[WARN] 输入包含未渲染的 Mermaid 块（```mermaid）。请使用 md_export.py 统一入口，"
            "它会自动渲染 Mermaid 为图片后再转换。",
            file=sys.stderr,
        )

    if convert_md_to_docx_pandoc(md_path, docx_path, reference_doc=reference_doc):
        return "pandoc"

    theme = fallback_theme
    if theme is None and claude_root is not None:
        theme = load_docx_fallback_theme(
            claude_root,
            ignore_styles=False,
            reference_doc=reference_doc,
        )
    if theme and theme.source != "default":
        print(f"[INFO] python-docx 回退样式来源: {theme.source}", file=sys.stderr)
    convert_md_to_docx_python(md_path, docx_path, fallback_theme=theme)
    return "python"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Markdown → DOCX (Document Export)")
    parser.add_argument("input", help="输入 Markdown 路径")
    parser.add_argument("output", help="输出 DOCX 路径")
    args = parser.parse_args()

    engine = convert_md_to_docx(Path(args.input), Path(args.output))
    if engine == "pandoc":
        print(f"[OK] DOCX 已生成 (Pandoc): {args.output}")
    else:
        print("[WARN] Pandoc 不可用，已使用 Python 回退")
        print(f"[OK] DOCX 已生成: {args.output}")


if __name__ == "__main__":
    main()
