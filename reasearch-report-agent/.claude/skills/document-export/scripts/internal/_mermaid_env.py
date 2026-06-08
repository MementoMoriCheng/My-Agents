# Mermaid CLI（mmdc）运行环境自愈：固定 Puppeteer 缓存目录，自动安装 Chromium，避免沙箱临时路径导致反复失败。

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# mmdc / puppeteer 报错中的 Chrome 版本号
CHROME_VERSION_RE = re.compile(r"Chrome \(ver\. ([0-9.]+)\)", re.IGNORECASE)
DEFAULT_CHROME_BUILD = "148.0.7778.97"


@dataclass
class MermaidRuntime:
    """mmdc 子进程使用的环境配置。"""

    env: dict[str, str]
    cache_dir: Path
    chrome_path: Path | None = None
    bootstrap_attempted: bool = False


def puppeteer_cache_dir(workspace_root: Path) -> Path:
    """项目内固定缓存，不随 Cursor 沙箱临时目录变化。"""
    cache = workspace_root / "workspace" / ".cache" / "puppeteer"
    cache.mkdir(parents=True, exist_ok=True)
    return cache


def mermaid_cli_package_dir() -> Path | None:
    """定位全局 @mermaid-js/mermaid-cli 包目录，供 npx puppeteer 使用匹配版本。"""
    try:
        result = subprocess.run(
            ["npm", "prefix", "-g"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    pkg = Path(result.stdout.strip()) / "node_modules" / "@mermaid-js" / "mermaid-cli"
    if (pkg / "package.json").is_file():
        return pkg
    return None


def _chrome_revision_from_package(mermaid_cli_dir: Path) -> str | None:
    """从 mermaid-cli 依赖的 puppeteer 包读取默认 Chromium 构建号。"""
    for rel in (
        "node_modules/puppeteer/package.json",
        "node_modules/puppeteer-core/package.json",
    ):
        pkg_json = mermaid_cli_dir / rel
        if not pkg_json.is_file():
            continue
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        # puppeteer v22+ 可能在 config 或附带文件中；常见为环境变量约定
        for key in ("chromiumRevision", "chromium_revision"):
            if data.get(key):
                return str(data[key])
    return None


def find_chrome_executable(cache_dir: Path) -> Path | None:
    """在指定 Puppeteer 缓存目录中查找 Chrome / headless-shell。"""
    if not cache_dir.is_dir():
        return None
    exes: list[Path] = []
    for pattern in ("chrome/**/chrome.exe", "chrome-headless-shell/**/chrome-headless-shell.exe"):
        exes.extend(cache_dir.glob(pattern))
    for pattern in ("chrome/**/chrome", "chrome-headless-shell/**/chrome-headless-shell"):
        exes.extend(cache_dir.glob(pattern))
    exes = [p for p in exes if p.is_file()]
    if not exes:
        return None
    return max(exes, key=lambda p: p.stat().st_mtime)


def discover_chrome_anywhere(stable_cache: Path) -> Path | None:
    """
    在稳定缓存、用户缓存、Cursor 沙箱历史目录中查找已安装的 Chromium。
    避免沙箱 ID 变化后重复下载。
    """
    candidates: list[Path] = [stable_cache, Path.home() / ".cache" / "puppeteer"]
    local_temp = Path(os.environ.get("LOCALAPPDATA", "")) / "Temp"
    if local_temp.is_dir():
        candidates.extend(local_temp.glob("cursor-sandbox-cache/*/puppeteer"))
    for cache in candidates:
        chrome = find_chrome_executable(cache)
        if chrome:
            return chrome
    return None


def install_chrome_browser(cache_dir: Path, version: str, mermaid_cli_dir: Path | None) -> bool:
    """在固定缓存下安装与 mmdc 匹配的 Chromium；失败时尝试 headless-shell。"""
    env = os.environ.copy()
    env["PUPPETEER_CACHE_DIR"] = str(cache_dir)
    cwd = str(mermaid_cli_dir) if mermaid_cli_dir else None
    targets = [f"chrome@{version}", "chrome-headless-shell"]
    for target in targets:
        cmd = ["npx", "--yes", "puppeteer", "browsers", "install", target]
        try:
            result = subprocess.run(
                cmd,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
                shell=platform.system() == "Windows",
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"[WARN] puppeteer install {target} 异常: {exc}", file=sys.stderr)
            continue
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "").strip()[:400]
            if err:
                print(f"[WARN] puppeteer install {target} 失败: {err}", file=sys.stderr)
            continue
        if find_chrome_executable(cache_dir):
            print(f"[OK] Chromium 已安装到 {cache_dir}", flush=True)
            return True
    return False


def parse_chrome_version_from_error(stderr: str) -> str:
    """从 mmdc 报错文本解析需要的 Chrome 版本。"""
    match = CHROME_VERSION_RE.search(stderr)
    return match.group(1) if match else DEFAULT_CHROME_BUILD


def build_mermaid_env(workspace_root: Path, chrome_path: Path | None) -> dict[str, str]:
    """构造子进程环境：强制使用项目内 Puppeteer 缓存。"""
    cache = puppeteer_cache_dir(workspace_root)
    env = os.environ.copy()
    env["PUPPETEER_CACHE_DIR"] = str(cache)
    # 避免继承 Cursor 沙箱临时 puppeteer 路径导致「已安装却找不到」
    if chrome_path and chrome_path.is_file():
        env["PUPPETEER_EXECUTABLE_PATH"] = str(chrome_path)
    return env


def prepare_mermaid_runtime(
    workspace_root: Path | None,
    *,
    auto_install: bool = True,
) -> MermaidRuntime:
    """
    导出前一次性准备 mmdc 环境：固定缓存、探测或安装 Chromium。
    智能体调用 md_export 时会自动执行，无需手工配置沙箱变量。
    """
    root = workspace_root or Path.cwd()
    cache = puppeteer_cache_dir(root)
    mermaid_dir = mermaid_cli_package_dir()
    chrome = discover_chrome_anywhere(cache)
    bootstrap = False

    if not chrome and auto_install:
        version = DEFAULT_CHROME_BUILD
        if mermaid_dir:
            version = _chrome_revision_from_package(mermaid_dir) or version
        bootstrap = True
        if install_chrome_browser(cache, version, mermaid_dir):
            chrome = discover_chrome_anywhere(cache)

    env = build_mermaid_env(root, chrome)
    return MermaidRuntime(
        env=env,
        cache_dir=cache,
        chrome_path=chrome,
        bootstrap_attempted=bootstrap,
    )


def ensure_chrome_after_failure(
    runtime: MermaidRuntime,
    workspace_root: Path,
    stderr: str,
) -> MermaidRuntime:
    """mmdc 报 Chrome 缺失时，按报错版本补装并重载 runtime（仅尝试一次）。"""
    if runtime.bootstrap_attempted and runtime.chrome_path:
        return runtime
    if "Could not find Chrome" not in stderr and "chrome" not in stderr.lower():
        return runtime

    version = parse_chrome_version_from_error(stderr)
    mermaid_dir = mermaid_cli_package_dir()
    if install_chrome_browser(runtime.cache_dir, version, mermaid_dir):
        chrome = discover_chrome_anywhere(runtime.cache_dir)
        env = build_mermaid_env(workspace_root, chrome)
        return MermaidRuntime(
            env=env,
            cache_dir=runtime.cache_dir,
            chrome_path=chrome,
            bootstrap_attempted=True,
        )
    return runtime


def shorten_render_error(stderr: str) -> str:
    """交付用 rendered.md 不写完整堆栈，只保留一行可读说明。"""
    if "Could not find Chrome" in stderr:
        return (
            "缺少 mmdc 所需的 Chromium；导出脚本已尝试在 "
            "workspace/.cache/puppeteer 自动安装。请在本机执行 npm 全局安装 "
            "@mermaid-js/mermaid-cli 后重新运行 md_export.py，或检查网络与 Node 环境。"
        )
    first = stderr.strip().splitlines()[0] if stderr.strip() else "mmdc 未生成图片"
    return first[:280] + ("…" if len(first) > 280 else "")
