"""
template-fill 共享常量与验证工具。

遵循 _style_common.py 模式，集中存放退出码、路径工具和验证函数。
"""

from __future__ import annotations

import zipfile
from pathlib import Path

# ── 退出代码 ──────────────────────────────────────────────────────────

EXIT_SUCCESS = 0
EXIT_FILE_NOT_FOUND = 1
EXIT_PASSWORD_PROTECTED = 2
EXIT_CORRUPTED_FILE = 89
EXIT_INTERNAL_ERROR = 99

ALLOWED_WRITE_STATUSES = {"filled", "no_data"}
SKIP_STATUSES = {"skipped"}

# ── 路径工具 ──────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent  # scripts/
SKILL_DIR = SCRIPT_DIR.parent                 # template-fill/


def find_claude_root() -> Path:
    """定位 .claude 目录。"""
    candidate = SKILL_DIR.parent.parent  # skills/ → .claude/
    if candidate.name == ".claude" and (candidate / "skills").exists():
        return candidate
    # 回退遍历
    current = candidate
    for _ in range(10):
        if current.name == ".claude" and (current / "skills").exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    return candidate


def find_workspace_root(claude_root: Path | None = None) -> Path:
    """定位 workspace/ 目录。"""
    if claude_root is None:
        claude_root = find_claude_root()
    return claude_root.parent / "workspace"


def root_reports_dir() -> Path:
    """工作区根目录下唯一允许的最终报告目录。"""
    claude_root = find_claude_root()
    return claude_root.parent / "reports"


def is_relative_to(path: Path, parent: Path) -> bool:
    """兼容旧 Python 的路径从属判断。"""
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def normalize_final_output_path(path: Path, label: str = "output") -> Path:
    """将模板填充最终输出路径强制归一到工作区根目录 reports/。"""
    reports_dir = root_reports_dir()
    candidate = path if path.is_absolute() else (Path.cwd() / path).resolve()
    candidate = candidate.resolve()
    if is_relative_to(candidate, reports_dir):
        return candidate
    corrected = reports_dir / candidate.name
    print(
        f"[WARN] {label} 输出路径不在工作区根目录 reports，已改写为: {corrected}",
        file=__import__("sys").stderr,
    )
    return corrected


def normalize_path(path: str | Path) -> str:
    """标准化路径文本，兼容相对路径与 Windows 分隔符。"""
    return str(Path(path)).replace("\\", "/").lower()


# ── 验证工具 ──────────────────────────────────────────────────────────


def is_valid_docx(path: Path) -> bool:
    """检查文件是否为有效 docx (ZIP 归档)。"""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            return "word/document.xml" in zf.namelist()
    except (zipfile.BadZipFile, FileNotFoundError, OSError):
        return False


def validate_slots_data(data: dict) -> list[str]:
    """验证 slots.yaml 数据，返回所有错误列表。"""
    errors: list[str] = []
    slots = data.get("slots", [])
    if not isinstance(slots, list):
        return ["slots 字段不是列表"]

    for slot in slots:
        sid = slot.get("id", "?")
        status = slot.get("status", "pending")
        value = slot.get("value", "")

        if status in SKIP_STATUSES:
            continue
        if status not in ALLOWED_WRITE_STATUSES:
            errors.append(f"{sid}: 非法状态 '{status}'（允许: filled, no_data, skipped）")
            continue
        if not value:
            errors.append(f"{sid}: 状态为 '{status}' 但 value 为空")

    return errors
