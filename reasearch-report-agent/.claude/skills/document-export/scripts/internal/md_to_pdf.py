"""
Document Export — Markdown 转 PDF（Playwright / Chromium 优先，WeasyPrint 回退）。

Usage:
  python skills/document-export/scripts/md_to_pdf.py input.md output.pdf
  python skills/document-export/scripts/md_to_pdf.py input.md output.pdf --title "报告标题"
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import markdown
except ImportError:
    markdown = None  # type: ignore

# 主色占位，可由 md_export 传入覆盖
DEFAULT_PRIMARY = "#1a5276"
DEFAULT_SECONDARY = "#1e8449"

CSS_TEMPLATE = """
@page {{
    size: A4;
    margin: 25mm 20mm 20mm 20mm;
    @top-center {{
        content: "HEADER_TEXT";
        font-family: "Microsoft YaHei", "Droid Sans Fallback", Helvetica, Arial, sans-serif;
        font-size: 8pt;
        color: #95a5a6;
        border-bottom: 0.5pt solid #ecf0f1;
        padding-bottom: 3mm;
    }}
    @bottom-center {{
        content: "第 " counter(page) " 页";
        font-family: "Microsoft YaHei", "Droid Sans Fallback", Helvetica, Arial, sans-serif;
        font-size: 8pt;
        color: #95a5a6;
        border-top: 0.8pt solid {primary};
        padding-top: 2mm;
    }}
}}
@page :first {{
    @top-center {{ content: none; }}
    @bottom-center {{ content: none; }}
}}
body {{
    font-family: "Microsoft YaHei", "Droid Sans Fallback", Helvetica, Arial, sans-serif;
    font-size: 10.5pt;
    line-height: 1.75;
    color: #2c3e50;
    text-align: justify;
}}
.cover {{
    page-break-after: always;
    text-align: center;
    padding-top: 45%;
}}
.cover h1 {{
    font-size: 28pt;
    color: {primary};
    margin-bottom: 8mm;
    font-weight: bold;
}}
.cover .subtitle {{ font-size: 14pt; color: #95a5a6; margin-bottom: 6mm; }}
.cover .meta {{ font-size: 11pt; color: #95a5a6; margin-bottom: 4mm; }}
.cover .divider {{
    width: 60%; margin: 8mm auto; border: none;
    border-top: 1.5pt solid {primary};
}}
h1 {{
    font-size: 20pt; color: {primary}; margin-top: 16mm; margin-bottom: 6mm;
    padding-bottom: 3mm; border-bottom: 2pt solid {primary};
    page-break-before: always; font-weight: bold;
}}
h2 {{ font-size: 14pt; color: {secondary}; margin-top: 10mm; margin-bottom: 5mm; font-weight: bold; }}
h3 {{ font-size: 12pt; color: #2e86c1; margin-top: 6mm; margin-bottom: 3mm; font-weight: bold; }}
h4 {{ font-size: 11pt; color: #5b2c6f; margin-top: 5mm; margin-bottom: 2mm; font-weight: bold; }}
p {{ margin-top: 1.5mm; margin-bottom: 1.5mm; orphans: 3; widows: 3; }}
blockquote {{
    margin: 4mm 0; padding: 4mm 4mm 4mm 10mm; background: #f8f9fa;
    border-left: 3pt solid {primary}; color: #5d6d7e; font-size: 10pt;
}}
strong, b {{ font-weight: bold; color: #1a252f; }}
code {{
    font-family: "Courier New", monospace; background: #fdf2e9; color: #c0392b;
    padding: 0.5mm 1.5mm; border-radius: 2pt; font-size: 9.5pt;
}}
pre {{
    background: #f4f6f7; padding: 3mm; font-size: 9pt; overflow-x: auto;
    border-left: 2pt solid {primary};
}}
table {{ width: 100%; border-collapse: collapse; margin: 4mm 0; font-size: 9.5pt; }}
thead th {{
    background: {primary}; color: white; padding: 3mm; text-align: left; font-weight: bold;
}}
tbody td {{ padding: 2.5mm 3mm; border-bottom: 0.5pt solid #bdc3c7; }}
tbody tr:nth-child(even) {{ background: #f8f9fa; }}
hr {{ border: none; border-top: 0.5pt solid #bdc3c7; margin: 4mm 0; }}
ul, ol {{ margin: 2mm 0; padding-left: 8mm; }}
li {{ margin-bottom: 1mm; }}
a {{ color: #2e86c1; text-decoration: none; }}
img {{ max-width: 100%; height: auto; margin: 4mm 0; }}
"""


def parse_md_meta(md_text: str) -> dict:
    """从 Markdown 文首提取标题与元信息。"""
    meta = {"title": None, "meta_lines": [], "author": "Report Agent"}
    lines = md_text.split("\n")

    for line in lines:
        if line.startswith("# "):
            meta["title"] = line[2:].strip()
            break

    for line in lines[:30]:
        stripped = line.strip()
        if stripped.startswith(">"):
            inner = stripped.lstrip(">").strip()
            if inner.startswith("**"):
                meta["meta_lines"].append(inner)
            elif "生成时间" in inner or "数据截止" in inner or "报告深度" in inner:
                meta["meta_lines"].append(inner)

    return meta


def build_css(primary: str = DEFAULT_PRIMARY, secondary: str = DEFAULT_SECONDARY) -> str:
    """生成 PDF 用 CSS。"""
    return CSS_TEMPLATE.format(primary=primary, secondary=secondary)


def md_to_html(
    md_text: str,
    title: str | None = None,
    subtitle: str = "商业分析报告",
    meta_lines: list | None = None,
    author: str = "Report Agent",
    primary_color: str = DEFAULT_PRIMARY,
    secondary_color: str = DEFAULT_SECONDARY,
    base_url: str | None = None,
) -> str:
    """将 Markdown 转为带封面的 HTML。"""
    if markdown is None:
        raise RuntimeError("需要安装 markdown: pip install markdown")

    html_body = markdown.markdown(
        md_text,
        extensions=["tables", "fenced_code", "nl2br"],
        output_format="html5",
    )

    first_h1 = re.search(r"<h1>(.*?)</h1>", html_body)
    if first_h1 and not title:
        title = first_h1.group(1)
    if first_h1:
        html_body = html_body.replace(first_h1.group(0), "", 1)

    title = title or "商业分析报告"
    css = build_css(primary_color, secondary_color).replace(
        "HEADER_TEXT", f"{title}  |  Report Agent"
    )

    meta_html = ""
    if meta_lines:
        meta_html = "".join(f"<div class='meta'>{line}</div>" for line in meta_lines)

    cover_html = f"""
    <div class="cover">
        <h1 style="page-break-before: avoid; border: none;">{title}</h1>
        <div class="subtitle">{subtitle}</div>
        {meta_html}
        <hr class="divider">
        <div class="meta">作者: {author}</div>
    </div>
    """

    base_tag = f'<base href="{base_url}/">' if base_url else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    {base_tag}
    <style>{css}</style>
</head>
<body>
{cover_html}
{html_body}
</body>
</html>"""


def _html_file_to_pdf_playwright(html_path: Path, pdf_path: Path) -> None:
    """使用 Playwright / Chromium 打印 PDF。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright 不可用，请先安装: pip install playwright；"
            "然后安装浏览器: python -m playwright install chromium"
        ) from exc

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
        except Exception as exc:
            raise RuntimeError(
                "Chromium 启动失败。请运行: python -m playwright install chromium；"
                "Linux/Docker 建议运行: python -m playwright install --with-deps chromium"
            ) from exc

        try:
            page = browser.new_page(viewport={"width": 1240, "height": 1754})
            page.set_default_timeout(60000)
            page.goto(html_path.resolve().as_uri(), wait_until="networkidle", timeout=60000)
            page.emulate_media(media="print")
            page.pdf(
                path=str(pdf_path),
                format="A4",
                print_background=True,
                prefer_css_page_size=True,
                margin={
                    "top": "25mm",
                    "bottom": "20mm",
                    "left": "20mm",
                    "right": "20mm",
                },
            )
        finally:
            browser.close()


def _html_to_pdf_weasyprint(html: str, md_path: Path, pdf_path: Path) -> None:
    """使用 WeasyPrint 作为备用 PDF 引擎。"""
    try:
        from weasyprint import HTML
    except Exception as exc:
        raise RuntimeError(
            "WeasyPrint 不可用；Windows 常见原因是缺少 GTK，Linux 精简环境常见原因是缺少 "
            "pango/cairo/gdk-pixbuf 等系统库"
        ) from exc

    HTML(string=html, base_url=str(md_path.parent.resolve())).write_pdf(str(pdf_path))


def convert_md_to_pdf(
    md_path: Path,
    pdf_path: Path,
    md_text: str | None = None,
    title: str | None = None,
    author: str = "Report Agent",
    primary_color: str = DEFAULT_PRIMARY,
    secondary_color: str = DEFAULT_SECONDARY,
) -> None:
    """将 Markdown 文件转为 PDF，优先使用 Chromium 打印。"""
    if md_text is None:
        md_text = md_path.read_text(encoding="utf-8")

    if re.search(r"```mermaid", md_text, re.IGNORECASE):
        print(
            "[WARN] 输入包含未渲染的 Mermaid 块（```mermaid）。请使用 md_export.py 统一入口，"
            "它会自动渲染 Mermaid 为图片后再转换。",
            file=sys.stderr,
        )

    meta = parse_md_meta(md_text)
    html = md_to_html(
        md_text,
        title=title or meta.get("title"),
        meta_lines=meta.get("meta_lines"),
        author=author,
        primary_color=primary_color,
        secondary_color=secondary_color,
        base_url=str(md_path.parent.resolve()),
    )

    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    # 保存中间 HTML（用于调试）
    html_path = pdf_path.with_suffix(".html")
    html_path.write_text(html, encoding="utf-8")

    try:
        _html_file_to_pdf_playwright(html_path, pdf_path)
        return
    except Exception as playwright_exc:
        print(
            f"[WARN] Playwright / Chromium 导出失败，尝试 WeasyPrint 回退: {playwright_exc}",
            file=sys.stderr,
        )

    try:
        _html_to_pdf_weasyprint(html, md_path, pdf_path)
    except Exception as weasyprint_exc:
        raise RuntimeError(
            "PDF 导出失败。Playwright / Chromium 和 WeasyPrint 均不可用。"
            f" WeasyPrint 错误: {weasyprint_exc}"
        ) from weasyprint_exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Markdown → PDF (Document Export)")
    parser.add_argument("input", help="输入 Markdown 路径")
    parser.add_argument("output", help="输出 PDF 路径")
    parser.add_argument("--title", default=None, help="报告标题")
    parser.add_argument("--author", default="Report Agent", help="作者")
    args = parser.parse_args()

    convert_md_to_pdf(
        Path(args.input),
        Path(args.output),
        title=args.title,
        author=args.author,
    )
    size_kb = Path(args.output).stat().st_size / 1024
    print(f"[OK] PDF 已生成: {args.output} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
