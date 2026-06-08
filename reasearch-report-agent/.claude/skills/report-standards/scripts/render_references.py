# -*- coding: utf-8 -*-
"""
从 bibliography.yaml 渲染文末「参考文献」Markdown 节。

正文使用 [1]、[2] 纯数字编号；yaml 内 id 仍为 REF001，cite_no 为显示序号。

Usage:
  python skills/report-standards/scripts/render_references.py workspace/sources/<report_id>/bibliography.yaml
  python skills/report-standards/scripts/render_references.py path/to/bibliography.yaml --append ../reports/xxx.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore


def _cite_no(ref: dict, index: int) -> int:
    """显示序号：优先 cite_no，否则按列表顺序 1 起编。"""
    n = ref.get("cite_no")
    if n is not None:
        return int(n)
    # 从 REF001 解析
    rid = ref.get("id", "")
    m = re.search(r"REF(\d+)", str(rid), re.I)
    if m:
        return int(m.group(1))
    return index + 1


def _clean_title(title: str) -> str:
    """去掉网页面包屑式标题，保留可读名称。"""
    t = (title or "").strip()
    if t.startswith(">") or " > " in t:
        parts = [p.strip() for p in re.split(r"\s*>\s*", t) if p.strip()]
        if parts:
            t = parts[-1]
    return t


def format_reference_line(ref: dict, cite_no: int) -> str:
    """单条：[n] 标题. 来源. URL（访问日期）"""
    title = _clean_title(ref.get("title") or "未命名文献")
    source = (ref.get("source_name") or "").strip()
    url = (ref.get("url") or "").strip()
    accessed = (ref.get("accessed_at") or "").strip()

    parts = [title]
    if source and source not in title:
        parts.append(source)
    line = f"[{cite_no}] {'. '.join(parts)}."

    if url:
        line += f" {url}"
        if accessed:
            line += f" （访问日期：{accessed}）"
    elif accessed:
        line += f" （访问日期：{accessed}）"

    return line


def render_references_section(bib: dict) -> str:
    refs = bib.get("references") or []
    if not refs:
        return "## 参考文献\n\n（暂无参考文献条目）\n"

    indexed = [( _cite_no(r, i), r) for i, r in enumerate(refs)]
    indexed.sort(key=lambda x: x[0])

    lines = ["## 参考文献", ""]
    for cite_no, ref in indexed:
        lines.append(format_reference_line(ref, cite_no))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def strip_existing_references(md_text: str) -> str:
    """移除文末已有参考文献节，便于重新追加。"""
    return re.sub(r"\n##+\s*参考文献[\s\S]*$", "\n", md_text.rstrip()) + "\n"


def main() -> None:
    if not yaml:
        print("[ERROR] 需要 PyYAML", file=sys.stderr)
        sys.exit(1)

    parser = argparse.ArgumentParser(description="渲染参考文献 Markdown 节")
    parser.add_argument("bibliography", help="bibliography.yaml 路径")
    parser.add_argument("--append", help="追加到指定 Markdown 报告（替换已有参考文献节）")
    parser.add_argument("-o", "--output", help="写入独立文件")
    args = parser.parse_args()

    bib_path = Path(args.bibliography)
    if not bib_path.exists():
        print(f"[ERROR] 文件不存在: {bib_path}", file=sys.stderr)
        sys.exit(1)

    bib = yaml.safe_load(bib_path.read_text(encoding="utf-8"))
    section = render_references_section(bib or {})

    if args.append:
        md_path = Path(args.append)
        text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
        text = strip_existing_references(text)
        md_path.write_text(text.rstrip() + "\n\n" + section, encoding="utf-8")
        print(f"[OK] 已追加参考文献到: {md_path}")
    elif args.output:
        out = Path(args.output)
        out.write_text(section, encoding="utf-8")
        print(f"[OK] 已写入: {out}")
    else:
        print(section)


if __name__ == "__main__":
    main()
