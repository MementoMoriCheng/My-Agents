# -*- coding: utf-8 -*-
"""
将 industry-harness / policy-harness 的 writing_rules 同步到 workspace/state/run-profile.yaml。

用法（项目根目录）:
  python .claude/skills/report-standards/scripts/run_profile_harness.py sync --report-id <id>
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

from delivery_checks import (  # noqa: E402
    RUN_PROFILE_PATH,
    collect_harness_writing_rules,
    load_run_profile,
    resolve_industry_key,
    resolve_report_type,
)


def _dump_run_profile(data: dict) -> None:
    if not yaml:
        raise RuntimeError("需要 PyYAML: pip install pyyaml")
    RUN_PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        data,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    RUN_PROFILE_PATH.write_text(text, encoding="utf-8")


def sync_harness_to_run_profile(
    report_id: str,
    *,
    quiet: bool = False,
    sync_report_type: bool = True,
) -> bool:
    """把 harness 写作规则写入 run-profile；report_id 须与 run-profile 一致。"""
    rp = load_run_profile()
    if not rp:
        if not quiet:
            print(f"[FAIL] 未找到 run-profile: {RUN_PROFILE_PATH}", file=sys.stderr)
        return False

    current_id = str(rp.get("report_id") or "").strip()
    if current_id and current_id != report_id:
        if not quiet:
            print(
                f"[FAIL] run-profile 当前 report_id={current_id}，"
                f"与请求的 {report_id} 不一致",
                file=sys.stderr,
            )
        return False

    rtype = resolve_report_type(report_id)
    industry = resolve_industry_key("", report_id)
    rules = collect_harness_writing_rules(rtype, industry, report_id)

    rp["report_id"] = report_id
    rp["profile_status"] = rp.get("profile_status") or "generated"
    if not rp.get("generated_at"):
        rp["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if sync_report_type:
        rp["report_type"] = rtype
        inp = rp.setdefault("input", {})
        inp["report_type"] = rtype

    sp = rp.setdefault("selected_profiles", {})
    if industry:
        sp["industry_harness"] = industry
        if not sp.get("industry_profile"):
            sp["industry_profile"] = industry

    rp["harness_writing_rules"] = rules
    if rtype == "policy_argumentation":
        rp["policy_harness_subtype"] = industry or ""

    _dump_run_profile(rp)

    if not quiet:
        print(f"[OK] 已同步 harness_writing_rules: {len(rules)} 条")
        print(f"     report_type={rtype} industry_harness={industry or '(未推断)'}")
        print(f"     路径: {RUN_PROFILE_PATH}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="run-profile harness 同步")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_sync = sub.add_parser("sync", help="同步 writing_rules 与 report_type")
    p_sync.add_argument("--report-id", required=True)
    p_sync.add_argument(
        "--no-report-type",
        action="store_true",
        help="不更新 report_type 字段",
    )
    args = parser.parse_args()

    if args.cmd == "sync":
        ok = sync_harness_to_run_profile(
            args.report_id,
            sync_report_type=not args.no_report_type,
        )
        return 0 if ok else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
