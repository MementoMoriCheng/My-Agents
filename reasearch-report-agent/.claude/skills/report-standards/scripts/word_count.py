"""
Report Agent — Markdown 报告字数统计与分章缺口分析。

Usage:
  # （在 .claude 目录下执行）
  python skills/report-standards/scripts/word_count.py ../reports/主题_report_20260526.md
  python skills/report-standards/scripts/word_count.py ../reports/xxx.md --target 50000
  python skills/report-standards/scripts/word_count.py ../reports/xxx.md --profile ultra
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

# ── 退出代码 ──────────────────────────────────────────────────────────

EXIT_SUCCESS = 0
EXIT_BELOW_TARGET = 2
EXIT_FILE_NOT_FOUND = 1
EXIT_INTERNAL_ERROR = 99

SCRIPT_DIR = Path(__file__).resolve().parent
PROFILES_PATH = SCRIPT_DIR.parent / "depth-profiles.yaml"

# 匹配一级章节：## 开头（排除 ###）
H2_PATTERN = re.compile(r"^##\s+(.+)$", re.MULTILINE)


def strip_markdown_syntax(text: str) -> str:
    """去除常见 Markdown 语法，保留可读正文用于字数统计。"""
    t = text
    t = re.sub(r"```[\s\S]*?```", "", t)
    t = re.sub(r"`[^`]+`", "", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"^#{1,6}\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*\d+\.\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.MULTILINE)
    t = re.sub(r"\|", " ", t)
    t = re.sub(r"[-=]{3,}", "", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def count_chars(text: str, *, strip_md: bool = True) -> int:
    """统计字符数（中文按字符计）。"""
    body = strip_markdown_syntax(text) if strip_md else text
    return len(body)


def split_by_chapters(text: str) -> list[tuple[str, str]]:
    """按 ## 一级章节拆分，返回 (标题, 正文) 列表。"""
    matches = list(H2_PATTERN.finditer(text))
    if not matches:
        return [("(全文)", text)]

    chapters: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        chapters.append((title, body))
    return chapters


def load_profile(name: str) -> dict | None:
    """从 depth-profiles.yaml 读取档位参数。"""
    if yaml is None:
        print("[WARN] pyyaml 未安装，无法读取配置文件", file=sys.stderr)
        return None
    if not PROFILES_PATH.exists():
        print(f"[WARN] 配置文件不存在: {PROFILES_PATH}", file=sys.stderr)
        return None
    data = yaml.safe_load(PROFILES_PATH.read_text(encoding="utf-8"))
    return (data or {}).get("profiles", {}).get(name)


def analyze_report(
    md_path: Path,
    *,
    target: int | None = None,
    profile: str | None = None,
    strip_md: bool = True,
) -> dict:
    """分析报告字数，返回统计结果字典。"""
    text = md_path.read_text(encoding="utf-8")
    total = count_chars(text, strip_md=strip_md)

    prof = load_profile(profile) if profile else None
    if prof and target is None:
        lo, hi = prof.get("target_chars", [0, 0])
        target = hi or lo

    section_min = None
    if prof:
        sc = prof.get("section_chars", [])
        if sc:
            section_min = sc[0]

    chapters = split_by_chapters(text)
    chapter_stats = []
    for title, body in chapters:
        n = count_chars(body, strip_md=strip_md)
        chapter_stats.append({"title": title, "chars": n})

    chapter_stats.sort(key=lambda x: x["chars"])
    short_chapters = []
    if section_min:
        for c in chapter_stats:
            if c["chars"] < section_min and c["title"] not in ("(全文)",):
                short_chapters.append(c)

    result = {
        "path": str(md_path.resolve()),
        "total_chars": total,
        "target_chars": target,
        "profile": profile,
        "section_min": section_min,
        "chapters": [{"title": c["title"], "chars": c["chars"]} for c in chapter_stats],
        "shortest": chapter_stats[:3] if chapter_stats else [],
        "short_chapters": short_chapters,
        "meets_target": target is None or total >= target,
    }
    return result


def print_report(result: dict) -> None:
    """打印人类可读统计摘要。"""
    print(f"文件: {result['path']}")
    print(f"总字数（去 Markdown）: {result['total_chars']}")
    if result["target_chars"]:
        status = "达标" if result["meets_target"] else "未达标"
        print(f"目标字数: {result['target_chars']} — {status}")
    if result["profile"]:
        print(f"档位: {result['profile']}")
    print()
    print("分章字数（升序）:")
    for c in result["chapters"]:
        flag = " [偏短]" if result["section_min"] and c["chars"] < result["section_min"] else ""
        print(f"  - {c['title']}: {c['chars']}{flag}")
    if result["short_chapters"]:
        print()
        print("建议扩写章节（低于本章最低字数）:")
        for c in result["short_chapters"]:
            print(f"  - {c['title']} ({c['chars']} 字)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Markdown 报告字数统计")
    parser.add_argument("input", help="Markdown 文件路径（相对于 .claude 目录）")
    parser.add_argument("--target", type=int, default=None, help="目标总字数")
    parser.add_argument(
        "--profile",
        choices=["brief", "standard", "deep", "ultra"],
        default=None,
        help="从 depth-profiles.yaml 读取目标与章节下限",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="不去除 Markdown 语法（默认去除）",
    )
    args = parser.parse_args()

    md_path = Path(args.input)
    if not md_path.exists():
        print(f"[ERROR] 文件不存在: {md_path}（提示：在 .claude 目录下执行）", file=sys.stderr)
        sys.exit(EXIT_FILE_NOT_FOUND)

    result = analyze_report(
        md_path,
        target=args.target,
        profile=args.profile,
        strip_md=not args.raw,
    )
    print_report(result)

    if result["target_chars"] and not result["meets_target"]:
        sys.exit(EXIT_BELOW_TARGET)

    sys.exit(EXIT_SUCCESS)


if __name__ == "__main__":
    main()
