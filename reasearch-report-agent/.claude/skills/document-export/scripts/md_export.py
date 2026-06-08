"""
Document Export — Markdown 统一导出 PDF + Word。

Usage（在 .claude 目录下）:
  python skills/document-export/scripts/md_export.py ../reports/主题_report_20260526.md
  python skills/document-export/scripts/md_export.py input.md --pdf out.pdf --docx out.docx
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from internal._mermaid_preprocess import (  # noqa: E402
    clear_report_mermaid_assets,
    preprocess_mermaid,
)
from internal.docx_fallback_styles import load_docx_fallback_theme  # noqa: E402
from internal.md_to_docx import convert_md_to_docx  # noqa: E402
from internal.md_to_pdf import convert_md_to_pdf, parse_md_meta  # noqa: E402

DEFAULT_PRIMARY = "#1a5276"
DEFAULT_SECONDARY = "#1e8449"


def find_claude_root(start: Path) -> Path:
    """定位 .claude 目录（含 skills/）。

    脚本位于 .claude/skills/document-export/scripts/，项目根在 .parent.parent.parent。
    """
    current = start.resolve().parent if start.is_file() else start.resolve()
    for _ in range(10):
        if (current / "skills" / "document-styles").exists() and (
            current / "agents"
        ).exists():
            return current
        nested = current / ".claude"
        if (nested / "skills").exists():
            return nested
        if current.parent == current:
            break
        current = current.parent
    # fallback: from scripts dir, go up 3 levels to .claude/
    import warnings
    fallback = SCRIPT_DIR.parent.parent.parent
    warnings.warn(f"find_claude_root 未找到 .claude（回退至 {fallback}）")
    return fallback


def workspace_root_from_claude(claude_root: Path) -> Path:
    """根据 .claude 目录定位工作区根目录。"""
    return claude_root.parent if claude_root.name == ".claude" else claude_root


def is_relative_to(path: Path, parent: Path) -> bool:
    """兼容旧 Python 的路径从属判断。"""
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def root_reports_dir(workspace_root: Path) -> Path:
    """工作区根目录下唯一允许的最终报告目录。"""
    return workspace_root / "reports"


def normalize_final_output_path(
    path: Path | None,
    reports_dir: Path,
    default_name: str,
    label: str,
    base_dir: Path | None = None,
) -> Path:
    """将最终输出路径强制归一到工作区根目录 reports。

    base_dir: 相对路径解析的基准目录（默认 Path.cwd()）。
    """
    candidate = Path(path) if path is not None else reports_dir / default_name
    if not candidate.is_absolute():
        base = base_dir or Path.cwd()
        candidate = (base / candidate).resolve()
    else:
        candidate = candidate.resolve()

    if is_relative_to(candidate, reports_dir):
        return candidate

    corrected = reports_dir / candidate.name
    print(
        f"[WARN] {label} 输出路径不在工作区根目录 reports，已改写为: {corrected}",
        file=sys.stderr,
    )
    return corrected


def prepare_canonical_markdown(md_path: Path, reports_dir: Path) -> Path:
    """确保主 Markdown 交付副本位于根目录 reports。"""
    canonical = reports_dir / md_path.name
    if md_path.resolve() == canonical.resolve():
        return md_path

    reports_dir.mkdir(parents=True, exist_ok=True)
    if canonical.exists():
        print(f"[WARN] 覆盖已有副本: {canonical}", file=sys.stderr)
    canonical.write_text(md_path.read_text(encoding="utf-8"), encoding="utf-8")
    print(
        f"[WARN] Markdown 不在工作区根目录 reports，已复制交付副本到: {canonical}",
        file=sys.stderr,
    )
    return canonical


def resolve_pandoc_reference_doc(claude_root: Path, ignore_styles: bool) -> Path | None:
    """解析文档画像模式生成的 Pandoc reference-doc 路径。"""
    if ignore_styles:
        return None

    project_root = workspace_root_from_claude(claude_root)
    # 运行时中间态在 workspace/state/，不是项目根 state/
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


def load_visual_colors(claude_root: Path) -> tuple[str, str]:
    """尝试从 document-styles/styles.md 读取配色。"""
    styles_path = claude_root / "skills" / "document-styles" / "styles.md"
    if not styles_path.exists():
        return DEFAULT_PRIMARY, DEFAULT_SECONDARY

    text = styles_path.read_text(encoding="utf-8")
    if "profile_status: generated" not in text:
        return DEFAULT_PRIMARY, DEFAULT_SECONDARY

    primary = DEFAULT_PRIMARY
    secondary = DEFAULT_SECONDARY

    m1 = re.search(r'primary:\s*["\']?([#0-9a-fA-F]{3,8})', text)
    m2 = re.search(r'secondary:\s*["\']?([#0-9a-fA-F]{3,8})', text)
    if m1:
        primary = m1.group(1)
    if m2:
        secondary = m2.group(1)
    return primary, secondary


def run_pre_export_quality_gate(
    md_path: Path,
    claude_root: Path,
    report_id: str = "",
) -> None:
    """导出前强制交付质量校验；失败则中止导出。"""
    qc_script = claude_root / "skills" / "report-standards" / "scripts" / "delivery_checks.py"
    if not qc_script.exists():
        print("[WARN] 未找到 delivery_checks.py，跳过导出前校验", file=sys.stderr)
        return

    workspace_root = workspace_root_from_claude(claude_root)
    rel_md = md_path
    try:
        rel_md = md_path.relative_to(workspace_root)
    except ValueError:
        rel_md = md_path

    rid = report_id.strip()
    if not rid:
        stem = md_path.stem.replace(".rendered", "")
        rid = stem

    cmd = [
        sys.executable,
        str(qc_script),
        str(rel_md),
        "--report-id",
        rid,
    ]
    print("[INFO] 导出前质量校验…", file=sys.stderr)
    proc = subprocess.run(
        cmd,
        cwd=str(claude_root),
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "导出前质量校验未通过。请先修复报告或运行: "
            f"python .claude/scripts/state_manager.py validate-delivery --report-id {rid}"
        )


def verify_export_artifacts(
    pdf_path: Path | None,
    docx_path: Path | None,
    export_pdf: bool,
    export_docx: bool,
) -> list[str]:
    """导出后检查交付文件是否存在且非空。"""
    issues: list[str] = []
    if export_pdf and pdf_path:
        if not pdf_path.exists():
            issues.append(f"PDF 未生成: {pdf_path}")
        elif pdf_path.stat().st_size < 1024:
            issues.append(f"PDF 文件过小（可能导出失败）: {pdf_path}")
    if export_docx and docx_path:
        if not docx_path.exists():
            issues.append(f"DOCX 未生成: {docx_path}")
        elif docx_path.stat().st_size < 2048:
            issues.append(f"DOCX 文件过小（可能导出失败）: {docx_path}")
    return issues


def export_markdown(
    md_path: Path,
    pdf_path: Path | None = None,
    docx_path: Path | None = None,
    export_pdf: bool = True,
    export_docx: bool = True,
    title: str | None = None,
    author: str = "Report Agent",
    skip_mermaid: bool = False,
    ignore_styles: bool = False,
    skip_quality_gate: bool = False,
    report_id: str = "",
) -> dict:
    """
    导出 Markdown 为 PDF 和/或 DOCX。
    返回导出状态与 Mermaid 渲染统计。
    """
    md_path = md_path.resolve()
    if not md_path.exists():
        raise FileNotFoundError(f"Markdown 不存在: {md_path}")

    claude_root = find_claude_root(md_path)
    workspace_root = workspace_root_from_claude(claude_root)
    reports_dir = root_reports_dir(workspace_root)
    reports_dir.mkdir(parents=True, exist_ok=True)
    canonical_md_path = prepare_canonical_markdown(md_path, reports_dir)

    if not skip_quality_gate:
        run_pre_export_quality_gate(canonical_md_path, claude_root, report_id)

    if export_pdf:
        pdf_path = normalize_final_output_path(
            pdf_path,
            reports_dir,
            f"{canonical_md_path.stem}.pdf",
            "PDF",
            base_dir=workspace_root,
        )
    if export_docx:
        docx_path = normalize_final_output_path(
            docx_path,
            reports_dir,
            f"{canonical_md_path.stem}.docx",
            "DOCX",
            base_dir=workspace_root,
        )

    if ignore_styles:
        primary, secondary = DEFAULT_PRIMARY, DEFAULT_SECONDARY
    else:
        primary, secondary = load_visual_colors(claude_root)
    md_text = canonical_md_path.read_text(encoding="utf-8")

    # 每份报告独立子目录，避免多报告共用 mermaid_01.png 互相覆盖
    report_assets_slug = canonical_md_path.stem
    assets_dir = reports_dir / "_assets" / report_assets_slug
    assets_rel_prefix = f"_assets/{report_assets_slug}"
    mermaid_stats = None
    rendered_md_path = reports_dir / f"{canonical_md_path.stem}.rendered{canonical_md_path.suffix}"
    if not skip_mermaid:
        cleared = clear_report_mermaid_assets(assets_dir)
        if cleared:
            print(f"[INFO] 已清理本报告旧图表 {cleared} 个: {assets_dir}")
        md_text, mermaid_stats = preprocess_mermaid(
            md_text,
            assets_dir,
            workspace_root=workspace_root,
            assets_rel_prefix=assets_rel_prefix,
        )
        rendered_md_path.write_text(md_text, encoding="utf-8")
        print(f"[OK] Rendered Markdown: {rendered_md_path}")
        if mermaid_stats.total and mermaid_stats.skipped:
            print(
                "[WARN] 检测到 Mermaid 图表，但未找到 mmdc，已在 rendered Markdown 中保留源码说明",
                file=sys.stderr,
            )
        for issue in mermaid_stats.issues:
            print(f"[WARN] Mermaid 图表 {issue.index}: {issue.reason}", file=sys.stderr)
    else:
        rendered_md_path = canonical_md_path

    meta = parse_md_meta(md_text)
    report_title = title or meta.get("title")

    result = {
        "pdf": "skip",
        "pdf_engine": None,
        "docx": "skip",
        "docx_engine": None,
        "rendered_md": str(rendered_md_path),
        "mermaid_total": mermaid_stats.total if mermaid_stats else 0,
        "mermaid_rendered": mermaid_stats.rendered if mermaid_stats else 0,
        "mermaid_failed": mermaid_stats.failed if mermaid_stats else 0,
        "mermaid_skipped": mermaid_stats.skipped if mermaid_stats else 0,
    }

    if export_pdf and pdf_path is not None:
        try:
            convert_md_to_pdf(
                rendered_md_path,
                pdf_path,
                md_text=md_text,
                title=report_title,
                author=author,
                primary_color=primary,
                secondary_color=secondary,
            )
            result["pdf"] = "ok"
            result["pdf_engine"] = "playwright-or-weasyprint"
            print(f"[OK] PDF: {pdf_path}")
        except Exception as e:
            result["pdf"] = "fail"
            print(f"[FAIL] PDF 导出失败: {e}", file=sys.stderr)

    reference_doc = resolve_pandoc_reference_doc(claude_root, ignore_styles)
    fallback_theme = load_docx_fallback_theme(
        claude_root,
        ignore_styles=ignore_styles,
        reference_doc=reference_doc,
    )

    if export_docx and docx_path is not None:
        try:
            if not shutil.which("pandoc"):
                print("[WARN] Pandoc 不可用，Word 将使用 Python 回退导出", file=sys.stderr)
                if fallback_theme.source != "default":
                    print(
                        f"[INFO] python-docx 回退样式: {fallback_theme.source}",
                        file=sys.stderr,
                    )
            elif reference_doc:
                print(f"[INFO] Word 使用 reference-doc: {reference_doc}", file=sys.stderr)
            engine = convert_md_to_docx(
                rendered_md_path,
                docx_path,
                md_text=md_text,
                reference_doc=reference_doc,
                fallback_theme=fallback_theme,
                claude_root=claude_root,
            )
            result["docx"] = "ok"
            result["docx_engine"] = engine
            if engine == "python":
                if reference_doc:
                    print(
                        "[WARN] 已生成 reference-doc，但 Pandoc 不可用，Word 回退引擎无法套用参考样式",
                        file=sys.stderr,
                    )
                print("[WARN] Pandoc 不可用，DOCX 已使用 Python 回退（建议安装 Pandoc 以获得更好排版）")
            engine_label = f"{engine}+reference" if engine == "pandoc" and reference_doc else engine
            print(f"[OK] DOCX ({engine_label}): {docx_path}")
        except Exception as e:
            result["docx"] = "fail"
            print(f"[FAIL] DOCX 导出失败: {e}", file=sys.stderr)

    if mermaid_stats and mermaid_stats.total:
        print(
            "[INFO] Mermaid: "
            f"总数 {mermaid_stats.total}, "
            f"已渲染 {mermaid_stats.rendered}, "
            f"失败 {mermaid_stats.failed}, "
            f"跳过 {mermaid_stats.skipped}"
        )

    artifact_issues = verify_export_artifacts(
        pdf_path if export_pdf else None,
        docx_path if export_docx else None,
        export_pdf,
        export_docx,
    )
    for issue in artifact_issues:
        print(f"[FAIL] {issue}", file=sys.stderr)
        if export_pdf:
            result["pdf"] = "fail"
        if export_docx:
            result["docx"] = "fail"

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Markdown → PDF + DOCX 统一导出")
    parser.add_argument("input", help="输入 Markdown 路径")
    parser.add_argument("--pdf", default=None, help="PDF 输出路径（默认同名 .pdf）")
    parser.add_argument("--docx", default=None, help="DOCX 输出路径（默认同名 .docx）")
    parser.add_argument("--title", default=None, help="报告标题")
    parser.add_argument("--author", default="Report Agent", help="作者")
    parser.add_argument("--skip-mermaid", action="store_true", help="跳过 Mermaid 预处理")
    parser.add_argument("--ignore-styles", action="store_true", help="忽略 document-styles/styles.md 配色")
    parser.add_argument("--pdf-only", action="store_true", help="仅导出 PDF")
    parser.add_argument("--docx-only", action="store_true", help="仅导出 DOCX")
    parser.add_argument(
        "--skip-quality-gate",
        action="store_true",
        help="跳过导出前 delivery_checks 质量校验（不推荐）",
    )
    parser.add_argument(
        "--report-id",
        default="",
        help="报告 ID，用于导出前质量校验",
    )
    args = parser.parse_args()

    if args.pdf_only and args.docx_only:
        parser.error("--pdf-only 与 --docx-only 不能同时使用")

    md_path = Path(args.input)
    pdf_path = Path(args.pdf) if args.pdf else None
    docx_path = Path(args.docx) if args.docx else None

    export_pdf = not args.docx_only
    export_docx = not args.pdf_only

    try:
        result = export_markdown(
            md_path,
            pdf_path=pdf_path,
            docx_path=docx_path,
            export_pdf=export_pdf,
            export_docx=export_docx,
            title=args.title,
            author=args.author,
            skip_mermaid=args.skip_mermaid,
            ignore_styles=args.ignore_styles,
            skip_quality_gate=args.skip_quality_gate,
            report_id=args.report_id,
        )
    except RuntimeError as e:
        print(f"[FAIL] {e}", file=sys.stderr)
        sys.exit(1)

    requested_outputs = []
    if export_pdf:
        requested_outputs.append("pdf")
    if export_docx:
        requested_outputs.append("docx")
    failures = [k for k in requested_outputs if result.get(k) == "fail"]
    successes = [k for k in requested_outputs if result.get(k) == "ok"]
    if failures and not successes:
        sys.exit(1)


if __name__ == "__main__":
    main()
