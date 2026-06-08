"""
Mermaid 代码块预处理：有 mmdc 时渲染为 PNG，否则保留代码块并记录原因。
导出前通过 _mermaid_env 固定 Puppeteer 缓存并自动安装 Chromium。
图片写入 reports/_assets/<报告文件名>/，避免多报告共用扁平目录时互相覆盖。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from internal._mermaid_env import (
    MermaidRuntime,
    ensure_chrome_after_failure,
    prepare_mermaid_runtime,
    shorten_render_error,
)

MERMAID_BLOCK = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
XYCHART_XAXIS = re.compile(r"^\s*x-axis\s*\[([^\]]+)\]\s*$", re.MULTILINE | re.IGNORECASE)


def _resolve_mmdc_command() -> list[str] | None:
    """解析 mmdc 可执行命令；无全局 mmdc 时回退 npx @mermaid-js/mermaid-cli。"""
    mmdc = shutil.which("mmdc")
    if mmdc:
        return [mmdc]
    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", "@mermaid-js/mermaid-cli"]
    return None


def sanitize_mermaid_code(code: str) -> str:
    """
    修正常见 Mermaid 语法问题（xychart-beta 的 x-axis 非数字标签须加引号）。
    与 report-standards/SKILL.md「Mermaid 图表使用规范」一致。
    """
    if "xychart-beta" not in code.lower():
        return code

    def _fix_axis(match: re.Match) -> str:
        inner = match.group(1)
        parts = [p.strip() for p in inner.split(",")]
        fixed: list[str] = []
        for part in parts:
            if not part:
                continue
            if part[0] in "\"'":
                fixed.append(part)
            elif re.fullmatch(r"[\d.]+", part):
                fixed.append(part)
            else:
                fixed.append(f'"{part}"')
        return "x-axis [" + ", ".join(fixed) + "]"

    return XYCHART_XAXIS.sub(_fix_axis, code)


def clear_report_mermaid_assets(assets_dir: Path) -> int:
    """删除本报告资产目录下旧的 mermaid_*.png，避免图表数量变少时残留旧文件。"""
    if not assets_dir.is_dir():
        return 0
    removed = 0
    for png in assets_dir.glob("mermaid_*.png"):
        png.unlink(missing_ok=True)
        removed += 1
    return removed


@dataclass
class MermaidRenderIssue:
    """记录单个 Mermaid 图表未渲染成功的原因。"""

    index: int
    reason: str


@dataclass
class MermaidPreprocessStats:
    """记录 Mermaid 预处理结果，供导出脚本输出清晰提示。"""

    total: int = 0
    rendered: int = 0
    skipped: int = 0
    failed: int = 0
    assets: list[str] = field(default_factory=list)
    issues: list[MermaidRenderIssue] = field(default_factory=list)
    runtime_bootstrapped: bool = False
    assets_rel_prefix: str = ""


def _run_mmdc(
    mmdc_cmd: list[str],
    mmd_path: str,
    png_path: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    """调用 mmdc 渲染单张图。"""
    return subprocess.run(
        [*mmdc_cmd, "-i", mmd_path, "-o", str(png_path), "-b", "white"],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )


def preprocess_mermaid(
    md_text: str,
    assets_dir: Path,
    workspace_root: Path | None = None,
    assets_rel_prefix: str | None = None,
) -> tuple[str, MermaidPreprocessStats]:
    """
    预处理 Markdown 中的 Mermaid 块。
    assets_rel_prefix：相对 reports/ 的图片路径前缀，如 _assets/20260604_xxx。
    返回 (新 md 文本, 渲染统计)。
    """
    stats = MermaidPreprocessStats()
    if not MERMAID_BLOCK.search(md_text):
        return md_text, stats

    rel_prefix = (assets_rel_prefix or "_assets").strip("/").replace("\\", "/")
    stats.assets_rel_prefix = rel_prefix

    root = workspace_root or Path.cwd()
    runtime: MermaidRuntime = prepare_mermaid_runtime(root, auto_install=True)
    stats.runtime_bootstrapped = runtime.bootstrap_attempted or bool(runtime.chrome_path)
    if runtime.chrome_path:
        print(f"[INFO] Mermaid 使用 Chromium: {runtime.chrome_path}", flush=True)
    elif runtime.bootstrap_attempted:
        print(
            "[WARN] Mermaid 自动安装 Chromium 未成功，图表可能保留源码块",
            flush=True,
        )

    mmdc_cmd = _resolve_mmdc_command()
    assets_dir.mkdir(parents=True, exist_ok=True)
    counter = [0]

    def _replace(match: re.Match) -> str:
        nonlocal runtime
        code = sanitize_mermaid_code(match.group(1).strip())
        counter[0] += 1
        idx = counter[0]
        stats.total += 1

        if not mmdc_cmd:
            stats.skipped += 1
            stats.issues.append(
                MermaidRenderIssue(
                    index=idx,
                    reason="未找到 mmdc/npx，请安装 Node.js 后执行: npm install -g @mermaid-js/mermaid-cli",
                )
            )
            return (
                f"\n> 图表 {idx} 未渲染：未找到 mmdc。请安装 Node.js 后执行 "
                f"`npm install -g @mermaid-js/mermaid-cli`，再重新运行 md_export.py。\n\n"
                f"```mermaid\n{code}\n```\n"
            )

        png_name = f"mermaid_{idx:02d}.png"
        png_path = assets_dir / png_name
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".mmd", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(code)
            mmd_path = tmp.name

        reason = "mmdc 未生成图片"
        try:
            result = _run_mmdc(mmdc_cmd, mmd_path, png_path, runtime.env)
            if result.returncode == 0 and png_path.exists():
                stats.rendered += 1
                rel = f"{rel_prefix}/{png_name}"
                stats.assets.append(rel)
                return f"\n![图表 {idx}]({rel})\n"

            stderr = result.stderr.strip() or result.stdout.strip()
            if "Could not find Chrome" in stderr:
                runtime = ensure_chrome_after_failure(runtime, root, stderr)
                retry = _run_mmdc(mmdc_cmd, mmd_path, png_path, runtime.env)
                if retry.returncode == 0 and png_path.exists():
                    stats.rendered += 1
                    rel = f"{rel_prefix}/{png_name}"
                    stats.assets.append(rel)
                    return f"\n![图表 {idx}]({rel})\n"
                stderr = retry.stderr.strip() or retry.stdout.strip() or stderr

            reason = shorten_render_error(stderr)
        except subprocess.TimeoutExpired:
            reason = "mmdc 渲染超时（>120s）"
        except OSError as exc:
            reason = f"mmdc 调用失败：{exc}"
        finally:
            Path(mmd_path).unlink(missing_ok=True)

        stats.failed += 1
        stats.issues.append(MermaidRenderIssue(index=idx, reason=reason))
        return f"\n> 图表 {idx} 未渲染：{reason}\n\n```mermaid\n{code}\n```\n"

    new_text = MERMAID_BLOCK.sub(_replace, md_text)
    return new_text, stats
