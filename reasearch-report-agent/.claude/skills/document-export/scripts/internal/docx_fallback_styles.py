"""
Document Export — python-docx 回退路径的动态样式解析。

优先级：pandoc-reference.docx 采样 > styles.md 的 visual > 内置默认。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# 内置默认（与 md_to_docx 原硬编码一致）
DEFAULT_FONT_FAMILY = "Microsoft YaHei"
DEFAULT_CODE_FONT = "Courier New"
DEFAULT_SIZES: dict[str, float] = {
    "h1": 20.0,
    "h2": 14.0,
    "h3": 12.0,
    "h4": 11.0,
    "p": 10.5,
    "blockquote": 10.5,
}
DEFAULT_COLORS: dict[str, str] = {
    "h1": "1a5276",
    "h2": "1e8449",
    "h3": "2e86c1",
    "h4": "5b2c6f",
    "p": "2c3e50",
    "blockquote": "5d6d7e",
}
DEFAULT_HEADING_SPACE: dict[str, tuple[float, float]] = {
    "h1": (16.0, 6.0),
    "h2": (10.0, 5.0),
    "h3": (6.0, 3.0),
    "h4": (5.0, 2.0),
}

PANDOC_TO_TAG = {
    "Heading 1": "h1",
    "Heading 2": "h2",
    "Heading 3": "h3",
    "Heading 4": "h4",
    "Heading 5": "h4",
    "Heading 6": "h4",
    "Normal": "p",
    "Body Text": "p",
}


@dataclass
class DocxFallbackTheme:
    """python-docx 回退导出使用的样式主题。"""

    font_family: str = DEFAULT_FONT_FAMILY
    code_font: str = DEFAULT_CODE_FONT
    sizes: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_SIZES))
    colors: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COLORS))
    heading_space: dict[str, tuple[float, float]] = field(
        default_factory=lambda: dict(DEFAULT_HEADING_SPACE)
    )
    source: str = "default"

    def size_pt(self, tag: str) -> float:
        return self.sizes.get(tag, DEFAULT_SIZES.get(tag, 10.5))

    def color_hex(self, tag: str) -> str:
        return self.colors.get(tag, DEFAULT_COLORS.get(tag, "2c3e50"))

    def heading_margins(self, tag: str) -> tuple[float, float]:
        return self.heading_space.get(tag, (6.0, 3.0))


def _parse_pt(value: Any) -> float | None:
    """解析 '18.0pt' / 18 / '18' 为磅值。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip().lower().rstrip("pt").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _normalize_color(value: Any) -> str | None:
    """转为 6 位十六进制（无 #）。"""
    if not value:
        return None
    s = str(value).strip().lstrip("#")
    if len(s) == 6 and re.fullmatch(r"[0-9a-fA-F]{6}", s):
        return s.lower()
    return None


def find_project_root(start: Path) -> Path:
    """定位含 .claude 与 workspace 的项目根。"""
    current = start.resolve()
    if current.is_file():
        current = current.parent
    for _ in range(12):
        if (current / ".claude").is_dir() and (current / "workspace").is_dir():
            return current
        if current.parent == current:
            break
        current = current.parent
    return start.resolve().parent if start.is_file() else start.resolve()


def resolve_reference_doc_path(project_root: Path) -> Path | None:
    """与 md_export.resolve_pandoc_reference_doc 相同的路径规则。"""
    ws_data = project_root / "workspace"
    applied = ws_data / "state" / "applied-style.yaml"
    if applied.is_file():
        try:
            data = yaml.safe_load(applied.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            data = {}
        rel = (data.get("export_constraints") or {}).get("pandoc_reference_docx")
        if rel:
            p = Path(rel)
            full = p.resolve() if p.is_absolute() else (ws_data / p).resolve()
            if full.is_file():
                return full

    run_profile = ws_data / "state" / "run-profile.yaml"
    if run_profile.is_file():
        try:
            rp = yaml.safe_load(run_profile.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            rp = {}
        rid = (rp.get("report_id") or "").strip()
        if rid:
            cand = (ws_data / "state" / rid / "pandoc-reference.docx").resolve()
            if cand.is_file():
                return cand
    return None


def load_styles_md_visual(claude_root: Path) -> dict[str, Any]:
    """读取 document-styles/styles.md 中的 visual 块。"""
    path = claude_root / "skills" / "document-styles" / "styles.md"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    if "profile_status: generated" not in text:
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        data = yaml.safe_load(parts[2]) or {}
    except yaml.YAMLError:
        return {}
    dp = data.get("document_profile") or {}
    return dp.get("visual") or {}


def _map_style_name_to_pandoc(style_name: str) -> str | None:
    """Word 样式名 → Pandoc 样式名（与 build_reference_doc 对齐）。"""
    if not style_name:
        return None
    raw = style_name.strip()
    lower = re.sub(r"\s+", " ", raw.lower())
    if lower in ("normal", "body text", "正文", "body"):
        return "Normal"
    for i in range(1, 7):
        for v in (f"heading {i}", f"heading{i}", f"标题 {i}", f"标题{i}", f"h{i}"):
            if lower == v or lower.replace(" ", "") == v.replace(" ", ""):
                return f"Heading {i}"
    if raw.startswith("标题"):
        m = re.search(r"(\d)", raw)
        if m:
            n = int(m.group(1))
            if 1 <= n <= 6:
                return f"Heading {n}"
    return None


def _run_spec(run) -> dict[str, Any]:
    spec: dict[str, Any] = {}
    if run is None:
        return spec
    font = run.font
    if font.name:
        spec["name"] = font.name
    if font.size is not None and font.size.pt:
        spec["size_pt"] = float(font.size.pt)
    if font.color and font.color.rgb:
        spec["color_rgb"] = str(font.color.rgb)
    return spec


def sample_theme_from_reference_docx(ref_path: Path) -> DocxFallbackTheme | None:
    """从 pandoc-reference.docx 或用户参考 docx 采样样式。"""
    try:
        from docx import Document
    except ImportError:
        return None

    doc = Document(str(ref_path))
    by_pandoc: dict[str, dict[str, Any]] = {}

    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if not text:
            continue
        sn = para.style.name if para.style else ""
        pk = _map_style_name_to_pandoc(sn) or sn
        if pk in by_pandoc:
            continue
        run = para.runs[0] if para.runs else None
        if run is None and para.style:
            try:
                spec = _run_spec(type("R", (), {"font": para.style.font})())
            except Exception:
                spec = {}
        else:
            spec = _run_spec(run)
        if spec:
            by_pandoc[pk] = spec

    # 直接读 Word 内置样式表（reference-doc 常无正文）
    try:
        from docx.enum.style import WD_STYLE_TYPE

        para_type = WD_STYLE_TYPE.PARAGRAPH
    except ImportError:
        para_type = 1

    for style in doc.styles:
        try:
            if style.type != para_type:
                continue
        except Exception:
            continue
        name = style.name
        if name in by_pandoc:
            continue
        try:
            spec = _run_spec(type("R", (), {"font": style.font})())
        except Exception:
            spec = {}
        if spec.get("name") or spec.get("size_pt"):
            by_pandoc[name] = spec

    if not by_pandoc:
        return None

    theme = DocxFallbackTheme(source=f"reference-doc:{ref_path.name}")
    for pandoc_name, tag in PANDOC_TO_TAG.items():
        spec = by_pandoc.get(pandoc_name) or by_pandoc.get(pandoc_name.replace(" ", ""))
        if not spec:
            continue
        if spec.get("name"):
            theme.font_family = spec["name"]
        if spec.get("size_pt"):
            theme.sizes[tag] = spec["size_pt"]
        if spec.get("color_rgb"):
            c = _normalize_color(spec["color_rgb"])
            if c:
                theme.colors[tag] = c

    return theme


def merge_visual_from_styles_md(theme: DocxFallbackTheme, visual: dict[str, Any]) -> DocxFallbackTheme:
    """用 styles.md 的 visual 补全/覆盖主题。"""
    if not visual:
        return theme
    fonts = visual.get("fonts") or {}
    sizes_raw = visual.get("sizes") or {}
    colors_raw = visual.get("colors") or {}

    body = fonts.get("body") or fonts.get("primary")
    if body:
        theme.font_family = str(body)

    for key, tag in (("H1", "h1"), ("H2", "h2"), ("H3", "h3"), ("H4", "h4"), ("body", "p")):
        pt = _parse_pt(sizes_raw.get(key))
        if pt:
            theme.sizes[tag] = pt

    primary = _normalize_color(colors_raw.get("primary"))
    secondary = _normalize_color(colors_raw.get("secondary"))
    if primary:
        theme.colors["h1"] = primary
    if secondary:
        theme.colors["h2"] = secondary

    if theme.source == "default":
        theme.source = "styles.md"
    else:
        theme.source += "+styles.md"
    return theme


def load_docx_fallback_theme(
    claude_root: Path,
    *,
    ignore_styles: bool = False,
    reference_doc: Path | None = None,
) -> DocxFallbackTheme:
    """
    解析 python-docx 回退主题。
    ignore_styles=True 时返回内置默认。
    """
    if ignore_styles:
        return DocxFallbackTheme(source="default (--ignore-styles)")

    project_root = find_project_root(claude_root)
    ref = reference_doc
    if ref is None:
        ref = resolve_reference_doc_path(project_root)

    theme: DocxFallbackTheme | None = None
    if ref and ref.is_file():
        theme = sample_theme_from_reference_docx(ref)

    visual = load_styles_md_visual(claude_root)
    if theme is None:
        theme = DocxFallbackTheme()
    theme = merge_visual_from_styles_md(theme, visual)

    if theme.source == "default" and visual:
        theme.source = "styles.md"
    return theme
