"""
Report Agent V2 — 统一状态管理。

提供 ReportState 类，作为全局报告状态的单点控制。
所有 skill 和 agent 通过此类读写状态，确保一致性。

Usage:
  # 新建任务
  state = ReportState.create("中国AI Agent行业研究", "ultra", "free_write")
  state.save()

  # 恢复检测
  state = ReportState.load("20260601_ai_agent")
  if state and state.is_recoverable():
      print(state.get_summary())

CLI:
  python .claude/scripts/state_manager.py create --topic "主题" --depth ultra [--skip-outline-confirm]
  python .claude/scripts/state_manager.py load --report-id <id>
  python .claude/scripts/state_manager.py latest
  python .claude/scripts/state_manager.py transition --report-id <id> --status researching
  python .claude/scripts/state_manager.py research-done --report-id <id>
  python .claude/scripts/state_manager.py outline-confirmed --report-id <id>
  python .claude/scripts/state_manager.py deliverable --report-id <id> --path reports/xxx.md
  python .claude/scripts/state_manager.py init-context --report-id <id>
  python .claude/scripts/state_manager.py can-write --report-id <id>
  python .claude/scripts/state_manager.py validate-delivery --report-id <id>
  python .claude/scripts/state_manager.py sync-run-profile-harness --report-id <id>

状态文件路径：workspace/state/<report_id>/report-state.json
章节上下文：workspace/state/<report_id>/chapter-context.yaml
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── 路径工具 ──────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent  # .claude/scripts/


def find_project_root() -> Path:
    """定位项目根目录。脚本在 .claude/scripts/，项目根即 SCRIPT_DIR 向上两级。"""
    candidate = SCRIPT_DIR.parent.parent
    if (candidate / ".claude").exists():
        return candidate
    # 回退：向上遍历
    current = candidate
    for _ in range(10):
        if (current / ".claude").exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    return candidate


WORKSPACE_DIR = find_project_root() / "workspace"
STATE_DIR = WORKSPACE_DIR / "state"
SOURCES_DIR = WORKSPACE_DIR / "sources"
OUTLINES_DIR = WORKSPACE_DIR / "outlines"
CHAPTERS_DIR = WORKSPACE_DIR / "chapters"
EXPORTS_DIR = WORKSPACE_DIR / "exports"


def reports_dir() -> Path:
    return find_project_root() / "reports"


def claude_dir() -> Path:
    return find_project_root() / ".claude"


# ── 状态机 ────────────────────────────────────────────────────────────

STATUS_TRANSITIONS = {
    "planning":     {"researching", "failed"},
    "researching":  {"outlining", "failed"},
    "outlining":    {"writing", "failed"},
    "writing":      {"exporting", "failed"},
    "exporting":    {"done", "failed"},
    "done":         set(),
    "failed":       {"planning"},
}

VALID_STATUSES = set(STATUS_TRANSITIONS.keys())
VALID_MODES = {"free_write", "style_profile", "template_fill"}
VALID_DEPTHS = {"brief", "standard", "deep", "ultra"}


# ── 核心类 ────────────────────────────────────────────────────────────

class ReportState:
    """报告全局状态。"""

    def __init__(self, data: dict) -> None:
        self.data = data
        self._dirty = False

    # ── 工厂 ──────────────────────────────────────────────────────────

    @classmethod
    def create(
        cls,
        topic: str,
        depth: str = "standard",
        mode: str = "free_write",
        *,
        skip_outline_confirm: bool = False,
    ) -> "ReportState":
        """创建新报告状态。"""
        assert depth in VALID_DEPTHS, f"无效 depth: {depth}"
        assert mode in VALID_MODES, f"无效 mode: {mode}"

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        report_id = cls._generate_id(topic)

        data: dict = {
            "report_id": report_id,
            "topic": topic,
            "status": "planning",
            "mode": mode,
            "depth": depth,
            "current_phase": 1,
            "current_chapter": None,
            "created_at": now,
            "updated_at": now,
            "outline_status": "pending",
            "skip_outline_confirm": skip_outline_confirm,
            "chapters": {},
            "word_count": {"current": 0, "target_min": 0, "target_max": 0},
            "research_tasks_total": 0,
            "research_tasks_done": 0,
            "recovery_available": True,
            "deliverable_path": None,
            "last_error": None,
        }
        state = cls(data)
        state.apply_depth_profile(depth)
        return state

    @staticmethod
    def _generate_id(topic: str) -> str:
        """生成 report_id: YYYYMMDD_topic_slug。"""
        from datetime import date
        d = date.today().strftime("%Y%m%d")
        slug = "".join(c if c.isalnum() else "_" for c in topic.lower())
        slug = "_".join(filter(None, slug.split("_")))
        slug = slug[:40]
        return f"{d}_{slug}" if slug else f"{d}_report"

    @classmethod
    def load(cls, report_id: str) -> "ReportState | None":
        """根据 report_id 恢复状态。"""
        path = STATE_DIR / report_id / "report-state.json"
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(data)
        except (json.JSONDecodeError, OSError):
            return None

    @classmethod
    def load_latest(cls) -> "ReportState | None":
        """加载最新的可恢复状态。"""
        if not STATE_DIR.exists():
            return None
        candidates = sorted(STATE_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for cand in candidates:
            state_path = cand / "report-state.json"
            if state_path.exists():
                try:
                    data = json.loads(state_path.read_text(encoding="utf-8"))
                    if data.get("recovery_available") and data.get("status") in (
                        "planning", "researching", "outlining", "writing",
                    ):
                        return cls(data)
                except (json.JSONDecodeError, OSError):
                    continue
        return None

    # ── 持久化 ────────────────────────────────────────────────────────

    def save(self) -> None:
        """持久化到 workspace/state/<report_id>/report-state.json。"""
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.data["updated_at"] = now
        dir_path = STATE_DIR / self.data["report_id"]
        dir_path.mkdir(parents=True, exist_ok=True)
        path = dir_path / "report-state.json"
        path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._dirty = False

    # ── 状态流转 ──────────────────────────────────────────────────────

    def update_status(self, new_status: str) -> None:
        """更新状态，校验合法转换。"""
        assert new_status in VALID_STATUSES, f"无效状态: {new_status}"
        current = self.data["status"]
        if new_status not in STATUS_TRANSITIONS.get(current, set()):
            allowed = STATUS_TRANSITIONS.get(current, set())
            raise ValueError(
                f"非法状态转换: {current} → {new_status}，"
                f"允许: {allowed}"
            )
        self.data["status"] = new_status
        self.data["current_phase"] = _phase_from_status(new_status)
        self._dirty = True

    def set_phase(self, phase: int) -> None:
        """直接设置阶段（用于细微推进）。"""
        assert 1 <= phase <= 5
        self.data["current_phase"] = phase
        self._dirty = True

    # ── 章节追踪 ──────────────────────────────────────────────────────

    def start_chapter(self, chapter_id: str, title: str = "") -> None:
        """标记章节开始。"""
        self.data["current_chapter"] = chapter_id
        self.data.setdefault("chapters", {}).setdefault(chapter_id, {
            "title": title or chapter_id,
            "status": "running",
            "word_count": 0,
            "source_count": 0,
        })
        self._dirty = True

    def complete_chapter(
        self,
        chapter_id: str,
        word_count: int = 0,
        source_count: int = 0,
    ) -> None:
        """标记章节完成。"""
        ch = self.data.setdefault("chapters", {}).setdefault(chapter_id, {
            "title": chapter_id,
            "status": "running",
            "word_count": 0,
            "source_count": 0,
        })
        ch["status"] = "done"
        ch["word_count"] = word_count
        ch["source_count"] = source_count
        self.data["current_chapter"] = None
        self.data["word_count"]["current"] = sum(
            c.get("word_count", 0) for c in self.data["chapters"].values()
        )
        self._dirty = True

    # ── 研究任务追踪 ──────────────────────────────────────────────────

    def set_research_tasks(self, total: int) -> None:
        self.data["research_tasks_total"] = total
        self.data["research_tasks_done"] = 0
        self._dirty = True

    def mark_research_task_done(self) -> None:
        self.data["research_tasks_done"] += 1
        self._dirty = True

    # ── 大纲状态 ──────────────────────────────────────────────────────

    def set_outline_status(self, status: str) -> None:
        assert status in {"pending", "generated", "confirmed", "done"}
        self.data["outline_status"] = status
        self._dirty = True

    # ── 字数 ──────────────────────────────────────────────────────────

    def set_word_count(self, current: int) -> None:
        self.data["word_count"]["current"] = current
        self._dirty = True

    def set_target(self, target_min: int, target_max: int) -> None:
        self.data["word_count"]["target_min"] = target_min
        self.data["word_count"]["target_max"] = target_max
        self._dirty = True

    def apply_depth_profile(self, depth: str | None = None) -> None:
        """从 depth-profiles.yaml 同步目标字数区间。"""
        depth = depth or self.data.get("depth", "standard")
        profiles_path = (
            claude_dir() / "skills" / "report-standards" / "depth-profiles.yaml"
        )
        if not profiles_path.exists():
            return
        import yaml

        cfg = yaml.safe_load(profiles_path.read_text(encoding="utf-8")) or {}
        profile = (cfg.get("profiles") or {}).get(depth)
        if not profile:
            return
        chars = profile.get("target_chars") or []
        if len(chars) >= 2:
            self.set_target(int(chars[0]), int(chars[1]))

    # ── 产出物 ────────────────────────────────────────────────────────

    def set_deliverable(self, path: str) -> None:
        self.data["deliverable_path"] = path
        self._dirty = True

    # ── 错误 ──────────────────────────────────────────────────────────

    def record_error(self, message: str) -> None:
        self.data["last_error"] = message
        self.update_status("failed")
        self._dirty = True

    # ── 查询 ──────────────────────────────────────────────────────────

    def is_recoverable(self) -> bool:
        """当前状态可恢复吗？"""
        if not self.data.get("recovery_available", True):
            return False
        return self.data.get("status") in (
            "planning", "researching", "outlining", "writing",
        )

    def get_summary(self) -> str:
        """生成紧凑状态摘要文本（供 Agent Prompt 注入）。"""
        d = self.data
        ch_info = ""
        if d.get("chapters"):
            total = len(d["chapters"])
            done = sum(1 for c in d["chapters"].values() if c.get("status") == "done")
            ch_info = f" | Chapters: {done}/{total}"
        wc = d.get("word_count", {})
        wc_info = f" | Words: {wc.get('current', 0)}"
        if wc.get("target_min"):
            wc_info += f"/{wc['target_min']}"
        rt = d.get("research_tasks_total", 0)
        rd = d.get("research_tasks_done", 0)
        rt_info = f" | Research: {rd}/{rt}" if rt else ""
        return (
            f"[State] Report: {d.get('topic', '?')} "
            f"| Status: {d.get('status', '?')} "
            f"| Phase: {d.get('current_phase', '?')}/5"
            f"{ch_info}"
            f"{wc_info}"
            f" | Outline: {d.get('outline_status', '?')}"
            f"{' | SkipOutlineConfirm: yes' if d.get('skip_outline_confirm') else ''}"
            f"{rt_info}"
            f" | Recovery: {'yes' if self.is_recoverable() else 'no'}"
        )

    # ── chapter-context 辅助 ──────────────────────────────────────────

    def init_chapter_context(self, outline: dict | None = None) -> Path:
        """初始化 chapter-context.yaml。"""
        ctx: dict = {
            "report_id": self.data["report_id"],
            "topic": self.data["topic"],
            "updated_at": self.data["updated_at"],
            "already_covered": [],
            "last_chapter": None,
            "key_findings_so_far": [],
            "repetition_warnings": [],
        }
        if outline and outline.get("chapters"):
            for ch in outline["chapters"][:1]:
                ctx["last_chapter"] = {
                    "id": ch.get("id"),
                    "title": ch.get("title"),
                    "summary": "初始章节",
                    "key_concepts_introduced": [],
                }
        path = self._chapter_context_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        import yaml
        path.write_text(
            yaml.dump(ctx, allow_unicode=True, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        return path

    def load_chapter_context(self) -> dict:
        """加载 chapter-context.yaml。"""
        path = self._chapter_context_path()
        if not path.exists():
            return {
                "already_covered": [],
                "last_chapter": None,
                "key_findings_so_far": [],
                "repetition_warnings": [],
            }
        import yaml
        try:
            return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception:
            return {}

    def update_chapter_context_after_chapter(
        self,
        chapter_id: str,
        concepts: list[str] | None = None,
        summary: str = "",
        findings: list[dict] | None = None,
    ) -> None:
        """写完一章后更新 context。"""
        import yaml
        ctx = self.load_chapter_context()
        if not ctx.get("report_id"):
            ctx["report_id"] = self.data["report_id"]
            ctx["topic"] = self.data["topic"]

        # 更新 last_chapter
        ctx["last_chapter"] = {
            "id": chapter_id,
            "title": self.data.get("chapters", {}).get(chapter_id, {}).get("title", chapter_id),
            "summary": summary,
            "key_concepts_introduced": concepts or [],
        }

        # 追加 already_covered
        covered = ctx.setdefault("already_covered", [])
        existing = {c["concept"] for c in covered if isinstance(c, dict)}
        for c in (concepts or []):
            if c not in existing:
                covered.append({"concept": c, "introduced_in": chapter_id})
                existing.add(c)

        # 追加 key_findings
        for f in (findings or []):
            ctx.setdefault("key_findings_so_far", []).append(f)

        ctx["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        path = self._chapter_context_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.dump(ctx, allow_unicode=True, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )

    def get_dedup_prompt_section(self) -> str:
        """生成防重复提示文本，供注入写作 prompt。"""
        ctx = self.load_chapter_context()
        lines = []
        covered = ctx.get("already_covered", [])
        if covered:
            lines.append("[防重复] 以下内容已在之前章节覆盖，本章避免重复：")
            for c in covered:
                if isinstance(c, dict):
                    lines.append(f"- {c.get('concept', '?')} ({c.get('introduced_in', '?')})")
        findings = ctx.get("key_findings_so_far", [])
        if findings:
            lines.append("\n[已有核心发现]（引用这些而非重新解释）：")
            for f in findings[-5:]:
                lines.append(f"- {f.get('finding', '?')} [{f.get('source', '?')}]")
        return "\n".join(lines) if lines else ""

    def _chapter_context_path(self) -> Path:
        return STATE_DIR / self.data["report_id"] / "chapter-context.yaml"

    def can_write_content(self) -> tuple[bool, list[str]]:
        """
        检查是否满足进入阶段四写作的前置条件。
        返回 (是否可写, 原因列表)。
        """
        reasons: list[str] = []
        depth = self.data.get("depth", "standard")
        report_id = self.data["report_id"]

        if depth in ("deep", "ultra"):
            bib_path = SOURCES_DIR / report_id / "bibliography.yaml"
            if not bib_path.exists():
                reasons.append(f"缺少 bibliography.yaml: workspace/sources/{report_id}/bibliography.yaml")
            else:
                reasons.extend(_quick_bibliography_issues(bib_path, depth))
            total = self.data.get("research_tasks_total", 0)
            done = self.data.get("research_tasks_done", 0)
            if total > 0 and done < total:
                reasons.append(f"阶段二未完成: research_tasks_done={done}/{total}")

        mode = self.data.get("mode", "free_write")
        skip_outline = bool(self.data.get("skip_outline_confirm", False))

        if mode in ("free_write", "style_profile"):
            outline_path = OUTLINES_DIR / f"{report_id}_outline.yaml"
            if not outline_path.exists():
                reasons.append(
                    f"缺少大纲文件: workspace/outlines/{report_id}_outline.yaml"
                )
            elif not skip_outline and self.data.get("outline_status") != "confirmed":
                reasons.append("大纲未确认 (outline_status != confirmed)")

        if depth == "ultra":
            packs_path = CHAPTERS_DIR / report_id / "chapter_packs.yaml"
            if not packs_path.exists():
                reasons.append(
                    f"ultra 缺少 chapter_packs.yaml: workspace/chapters/{report_id}/chapter_packs.yaml"
                )

        return (len(reasons) == 0, reasons)

    def resolve_deliverable_md(self) -> Path | None:
        """解析交付 Markdown 路径。"""
        raw = self.data.get("deliverable_path")
        if raw:
            p = Path(raw)
            if not p.is_absolute():
                p = find_project_root() / p
            if p.exists():
                return p.resolve()
        report_id = self.data["report_id"]
        reports = reports_dir()
        if not reports.exists():
            return None
        candidates = sorted(
            reports.glob(f"*{report_id}*.md"),
            key=lambda x: x.stat().st_mtime,
            reverse=True,
        )
        for c in candidates:
            if ".rendered." not in c.name:
                return c.resolve()
        return None

    def validate_delivery_gate(self, *, strict_warnings: bool = False) -> tuple[bool, list[str]]:
        """
        交付闸门：字数 + 质量校验（标记 done / 导出前调用）。
        返回 (是否通过, 原因列表)。
        """
        reasons: list[str] = []
        md_path = self.resolve_deliverable_md()
        if not md_path:
            reasons.append(
                "未找到交付 Markdown：请先 deliverable --path reports/xxx.md"
            )
            return False, reasons

        depth = self.data.get("depth", "standard")
        report_id = self.data["report_id"]
        claude = claude_dir()
        scripts = claude / "skills" / "report-standards" / "scripts"
        wc_script = scripts / "word_count.py"
        qc_script = scripts / "delivery_checks.py"

        if not wc_script.exists() or not qc_script.exists():
            reasons.append("缺少校验脚本 word_count.py / delivery_checks.py")
            return False, reasons

        python = sys.executable
        project_root = find_project_root()
        md_arg = str(md_path.resolve())

        # 交付前若 run-profile 规则为空且 report_id 一致，尝试同步 harness 写作规则
        try:
            sync_script = scripts / "run_profile_harness.py"
            rp_path = WORKSPACE_DIR / "state" / "run-profile.yaml"
            need_sync = False
            if sync_script.exists() and rp_path.is_file():
                import yaml as _yaml

                raw = _yaml.safe_load(rp_path.read_text(encoding="utf-8")) or {}
                if raw.get("report_id") == report_id and not (raw.get("harness_writing_rules") or []):
                    need_sync = True
            if need_sync:
                subprocess.run(
                    [python, str(sync_script), "sync", "--report-id", report_id],
                    cwd=str(project_root),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
        except Exception:
            pass

        def _safe_print(msg: str, *, err: bool = False) -> None:
            stream = sys.stderr if err else sys.stdout
            try:
                stream.write(msg + "\n")
                stream.flush()
            except UnicodeEncodeError:
                stream.buffer.write((msg + "\n").encode("utf-8", errors="replace"))
                stream.flush()

        wc_cmd = [
            python,
            str(wc_script),
            md_arg,
            "--profile",
            depth,
        ]
        target_min = int(self.data.get("word_count", {}).get("target_min") or 0)
        if target_min > 0:
            wc_cmd.extend(["--target", str(target_min)])
        wc_proc = subprocess.run(
            wc_cmd,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if wc_proc.stdout:
            _safe_print(wc_proc.stdout.rstrip())
        if wc_proc.returncode != 0:
            reasons.append("word_count 未达标（见上方统计）")
            if wc_proc.stderr:
                reasons.append(wc_proc.stderr.strip()[:200])

        # 质量
        qc_cmd = [
            python,
            str(qc_script),
            md_arg,
            "--report-id",
            report_id,
            "--profile",
            depth,
            "--state-depth",
            depth,
        ]
        if "军用" in self.data.get("topic", ""):
            qc_cmd.extend(["--industry", "defense_software"])
        if strict_warnings:
            qc_cmd.append("--strict-warnings")
        qc_proc = subprocess.run(
            qc_cmd,
            cwd=str(project_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if qc_proc.stdout:
            _safe_print(qc_proc.stdout.rstrip())
        if qc_proc.stderr:
            _safe_print(qc_proc.stderr.rstrip(), err=True)
        if qc_proc.returncode != 0:
            reasons.append("delivery_checks 未通过")

        return (len(reasons) == 0, reasons)

    # ── 序列化 ────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return dict(self.data)

    def __repr__(self) -> str:
        return (
            f"<ReportState {self.data.get('report_id')} "
            f"status={self.data.get('status')}>"
        )


# ── 内部帮助 ──────────────────────────────────────────────────────────

def _quick_bibliography_issues(bib_path: Path, depth: str) -> list[str]:
    """can-write 阶段对 bibliography 做轻量检查。"""
    issues: list[str] = []
    try:
        import yaml

        bib = yaml.safe_load(bib_path.read_text(encoding="utf-8")) or {}
        refs = bib.get("references") or []
        min_entries = 15 if depth == "ultra" else 10 if depth == "deep" else 0
        if min_entries and len(refs) < min_entries:
            issues.append(f"bibliography 条目不足: {len(refs)} < {min_entries}")
    except Exception as e:
        issues.append(f"bibliography.yaml 无法解析: {e}")
    return issues


def _phase_from_status(status: str) -> int:
    mapping = {
        "planning": 1,
        "researching": 2,
        "outlining": 3,
        "writing": 4,
        "exporting": 5,
        "done": 5,
        "failed": 0,
    }
    return mapping.get(status, 1)


# ── CLI ───────────────────────────────────────────────────────────────

def _require_state(report_id: str) -> "ReportState":
    """加载状态，不存在则退出。"""
    import sys

    state = ReportState.load(report_id)
    if not state:
        print(f"[ERROR] 未找到报告状态: {report_id}", file=sys.stderr)
        sys.exit(1)
    return state


def main() -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Report Agent 状态管理")
    parser.add_argument(
        "action",
        choices=[
            "create",
            "load",
            "latest",
            "summary",
            "transition",
            "research-done",
            "outline-confirmed",
            "deliverable",
            "init-context",
            "can-write",
            "validate-delivery",
            "sync-run-profile-harness",
        ],
    )
    parser.add_argument("--topic", default="test")
    parser.add_argument("--depth", choices=list(VALID_DEPTHS), default="standard")
    parser.add_argument("--mode", choices=list(VALID_MODES), default="free_write")
    parser.add_argument("--report-id")
    parser.add_argument(
        "--status",
        choices=list(VALID_STATUSES),
        help="transition 目标状态",
    )
    parser.add_argument("--path", help="deliverable 相对或绝对路径")
    parser.add_argument(
        "--skip-outline-confirm",
        action="store_true",
        help="阶段一用户说「直接做/不用确认」时设置，跳过大纲人工确认闸门",
    )
    args = parser.parse_args()

    if args.action == "create":
        state = ReportState.create(
            args.topic,
            args.depth,
            args.mode,
            skip_outline_confirm=args.skip_outline_confirm,
        )
        state.save()
        print(f"[OK] 创建报告: {state.data['report_id']}")
        print(f"[INFO] 状态目录: workspace/state/{state.data['report_id']}/")
        print(state.get_summary())

    elif args.action == "load":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = ReportState.load(args.report_id)
        if state:
            print(f"[OK] 加载报告: {state.data['report_id']}")
            print(state.get_summary())
        else:
            print(f"[ERROR] 未找到: {args.report_id}")
            sys.exit(1)

    elif args.action == "latest":
        state = ReportState.load_latest()
        if state:
            print(f"[OK] 最新可恢复: {state.data['report_id']}")
            print(state.get_summary())
        else:
            print("[INFO] 无可恢复报告")

    elif args.action == "summary":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = ReportState.load(args.report_id)
        if state:
            print(state.get_summary())
        else:
            print(f"[ERROR] 未找到: {args.report_id}")
            sys.exit(1)

    elif args.action == "transition":
        if not args.report_id or not args.status:
            print("[ERROR] transition 需要 --report-id 与 --status", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        if args.status == "done":
            ok, reasons = state.validate_delivery_gate()
            if not ok:
                print("[FAIL] 无法标记 done，交付闸门未通过:")
                for r in reasons:
                    print(f"  - {r}")
                sys.exit(2)
        state.update_status(args.status)
        state.save()
        print(f"[OK] 状态已更新: {args.status}")
        print(state.get_summary())

    elif args.action == "research-done":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        state.mark_research_task_done()
        state.save()
        print(f"[OK] 研究进度: {state.data['research_tasks_done']}/{state.data['research_tasks_total']}")

    elif args.action == "outline-confirmed":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        state.set_outline_status("confirmed")
        if state.data["status"] == "outlining":
            state.update_status("writing")
        state.save()
        print("[OK] 大纲已确认，可进入写作阶段")
        print(state.get_summary())

    elif args.action == "deliverable":
        if not args.report_id or not args.path:
            print("[ERROR] deliverable 需要 --report-id 与 --path", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        state.set_deliverable(args.path)
        state.save()
        print(f"[OK] 交付物路径已记录: {args.path}")

    elif args.action == "init-context":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        path = state.init_chapter_context()
        print(f"[OK] chapter-context 已初始化: {path}")

    elif args.action == "can-write":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        ok, reasons = state.can_write_content()
        if ok:
            print("[OK] 满足写作前置条件，可进入阶段四")
            sys.exit(0)
        print("[FAIL] 不满足写作前置条件:")
        for r in reasons:
            print(f"  - {r}")
        sys.exit(2)

    elif args.action == "validate-delivery":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        state = _require_state(args.report_id)
        ok, reasons = state.validate_delivery_gate()
        if ok:
            print("[OK] 交付闸门通过（字数 + 质量校验）")
            sys.exit(0)
        print("[FAIL] 交付闸门未通过:")
        for r in reasons:
            try:
                print(f"  - {r}")
            except UnicodeEncodeError:
                sys.stdout.buffer.write(f"  - {r}\n".encode("utf-8", errors="replace"))
        sys.exit(2)

    elif args.action == "sync-run-profile-harness":
        if not args.report_id:
            print("[ERROR] --report-id 必填", file=sys.stderr)
            sys.exit(1)
        sync_script = claude_dir() / "skills" / "report-standards" / "scripts" / "run_profile_harness.py"
        proc = subprocess.run(
            [sys.executable, str(sync_script), "sync", "--report-id", args.report_id],
            cwd=str(find_project_root()),
        )
        sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
