# -*- coding: utf-8 -*-
"""
报告交付质量校验核心逻辑 + CLI 入口。

Usage:
  python skills/report-standards/scripts/delivery_checks.py ../reports/xxx.md --report-id <id> --profile ultra
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

SCRIPT_DIR = Path(__file__).resolve().parent
STANDARDS_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent.parent.parent
WORKSPACE = PROJECT_ROOT / "workspace"
OUTLINES_DIR = WORKSPACE / "outlines"
INDUSTRY_PROFILES_PATH = STANDARDS_DIR / "industry-profiles.yaml"
INDUSTRY_HARNESS_PATH = STANDARDS_DIR / "industry-harness.yaml"
POLICY_HARNESS_PATH = STANDARDS_DIR / "policy-harness.yaml"
DEPTH_PROFILES_PATH = STANDARDS_DIR / "depth-profiles.yaml"
RUN_PROFILE_PATH = WORKSPACE / "state" / "run-profile.yaml"

# 历史别名 / 文档写法 → industry-profiles.yaml 与 industry-harness.yaml 的注册 key
INDUSTRY_KEY_ALIASES: dict[str, str] = {
    "internet/tech": "internet",
    "internet_tech": "internet",
    "internet-tech": "internet",
    "tmt/互联网": "internet",
    "tmt": "internet",
}

MERMAID_BLOCK = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
XYCHART_XAXIS_BAD = re.compile(
    r"x-axis\s*\[([^\]]+)\]",
    re.IGNORECASE,
)

PLACEHOLDER_PATTERNS = [
    r"素材缺失",
    r"请用户补充",
    r"TODO",
    r"待补充素材",
    r"无法生成详细内容",
]

REJECTED_URL_FRAGMENTS = [
    "fanwen",
    "diyifanwen",
    "renrendoc",
    "book118",
    "max.book118",
    "baike.baidu",
    "noteview",
    "blog.csdn",
    "fanruan.com",
    "zhihu.com/p/",
    "zhuanlan.zhihu.com",
    "word.baidu.com",
]

# 无 URL 允许的 source_type / 标题特征
URL_OPTIONAL_SOURCE_TYPES = {
    "军标",
    "国标军标",
    "国家标准",
    "法规",
    "规章",
    "规范",
    "政策文件",
}
URL_OPTIONAL_TITLE_PATTERNS = [
    re.compile(r"GJB\s*\d", re.I),
    re.compile(r"军装规"),
    re.compile(r"国家军用标准"),
]

H2_PATTERN = re.compile(r"^##\s+(.+)$", re.MULTILINE)
H3_PATTERN = re.compile(r"^###\s+(.+)$", re.MULTILINE)
CITE_PATTERN = re.compile(r"\[(\d{1,3})\](?!\()")
REF_LEGACY_PATTERN = re.compile(r"\[REF(\d{3})\]")
MECHANISM_HEADING_PATTERN = re.compile(
    r"^#{3,4}\s+.+?(制度|机制|办法|规范)\s*$", re.MULTILINE
)
CASE_STANDARD_PATTERN = re.compile(
    r"(案例|实践|GJB\s*\d|军装规|条例|标准\s*\d|软件工厂|DevSecOps|功能点)",
    re.I,
)


def find_project_root() -> Path:
    candidate = SCRIPT_DIR.parent.parent.parent
    if (candidate / ".claude").exists():
        return candidate
    return PROJECT_ROOT


def strip_markdown_for_count(text: str) -> str:
    t = text
    t = re.sub(r"```[\s\S]*?```", "", t)
    t = re.sub(r"`[^`]+`", "", t)
    t = re.sub(r"^#{1,6}\s+", "", t, flags=re.MULTILINE)
    t = re.sub(r"\s+", " ", t)
    return t.strip()


def count_body_chars(text: str) -> int:
    return len(strip_markdown_for_count(text))


def load_yaml(path: Path) -> dict | None:
    if not yaml or not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_run_profile() -> dict | None:
    return load_yaml(RUN_PROFILE_PATH)


def normalize_industry_key(raw: str) -> str:
    """
    将 industry_profile / industry_harness 归一为 harness 注册 key。
    兼容 internet/tech、internet_tech 等历史写法。
    """
    if not raw or not str(raw).strip():
        return ""
    original = str(raw).strip()
    folded = original.lower().replace(" ", "")
    if folded in INDUSTRY_KEY_ALIASES:
        return INDUSTRY_KEY_ALIASES[folded]

    data = load_yaml(INDUSTRY_PROFILES_PATH)
    profiles = (data or {}).get("profiles") or {}
    if folded in profiles:
        return folded

    for prof_key, prof in profiles.items():
        for alias in prof.get("aliases") or []:
            alias_norm = str(alias).strip().lower()
            if alias_norm == original.lower() or alias_norm.replace(" ", "") == folded:
                return prof_key
    return folded


def load_bibliography(report_id: str) -> dict | None:
    if not report_id:
        return None
    return load_yaml(WORKSPACE / "sources" / report_id / "bibliography.yaml")


def load_chapter_status(report_id: str) -> dict | None:
    if not report_id:
        return None
    return load_yaml(WORKSPACE / "chapters" / report_id / "chapter_status.yaml")


def load_chapter_packs(report_id: str) -> dict | None:
    if not report_id:
        return None
    return load_yaml(WORKSPACE / "chapters" / report_id / "chapter_packs.yaml")


def load_outline(report_id: str) -> dict | None:
    if not report_id:
        return None
    path = OUTLINES_DIR / f"{report_id}_outline.yaml"
    return load_yaml(path)


def load_depth_profile(name: str) -> dict | None:
    data = load_yaml(DEPTH_PROFILES_PATH)
    if not data:
        return None
    return (data.get("profiles") or {}).get(name)


def resolve_effective_profile(
    cli_profile: str | None,
    state_depth: str | None = None,
    report_id: str | None = None,
) -> str:
    """CLI 未指定时从 run-profile / outline / report-state 推断档位。"""
    if cli_profile:
        return cli_profile
    rp = load_run_profile()
    if rp and report_id and rp.get("report_id") == report_id:
        inp = rp.get("input") or {}
        depth = inp.get("depth_profile") or inp.get("depth")
        if depth in ("brief", "standard", "deep", "ultra"):
            return depth
    if report_id:
        ol = load_outline(report_id)
        if ol:
            d = ol.get("depth")
            if d in ("brief", "standard", "deep", "ultra"):
                return d
    if state_depth in ("brief", "standard", "deep", "ultra"):
        return state_depth
    return "standard"


def resolve_report_type(report_id: str | None = None) -> str:
    rp = load_run_profile()
    if rp and report_id and rp.get("report_id") == report_id:
        inp_rt = (rp.get("input") or {}).get("report_type")
        if inp_rt in ("industry_research", "policy_argumentation"):
            return inp_rt
        rt = rp.get("report_type")
        if rt in ("industry_research", "policy_argumentation"):
            return rt
    if report_id:
        ol = load_outline(report_id)
        if ol:
            ol_rt = ol.get("report_type")
            if ol_rt in ("industry_research", "policy_argumentation"):
                return ol_rt
            style = str(ol.get("style") or "")
            if "论证" in style or "制度" in style:
                return "policy_argumentation"
        bib = load_bibliography(report_id)
        if bib:
            bib_rt = bib.get("report_type")
            if bib_rt in ("industry_research", "policy_argumentation"):
                return bib_rt
    if rp and not report_id:
        return rp.get("report_type") or "industry_research"
    return "industry_research"


def resolve_industry_key(cli_industry: str, report_id: str | None = None) -> str:
    if cli_industry:
        return normalize_industry_key(cli_industry)
    rp = load_run_profile()
    if rp and report_id and rp.get("report_id") == report_id:
        sp = rp.get("selected_profiles") or {}
        raw = sp.get("industry_harness") or sp.get("industry_profile") or ""
        if raw:
            return normalize_industry_key(raw)
    if report_id:
        ol = load_outline(report_id)
        topic = str((ol or {}).get("topic") or "")
        if any(k in topic for k in ("军用", "国防", "GJB", "装备软件")):
            return "defense_software"
    return ""


def ref_url_required(ref: dict) -> bool:
    if ref.get("url_optional") is True:
        return False
    st = str(ref.get("source_type") or "")
    if st in URL_OPTIONAL_SOURCE_TYPES:
        return False
    title = str(ref.get("title") or "")
    for pat in URL_OPTIONAL_TITLE_PATTERNS:
        if pat.search(title):
            return False
    return True


def split_by_h2(text: str) -> list[tuple[str, str]]:
    matches = list(H2_PATTERN.finditer(text))
    if not matches:
        return [("(全文)", text)]
    chapters: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chapters.append((title, text[start:end].strip()))
    return chapters


def _cite_no_from_ref(ref: dict, index: int) -> int:
    n = ref.get("cite_no")
    if n is not None:
        return int(n)
    rid = ref.get("id", "")
    m = re.search(r"REF(\d+)", str(rid), re.I)
    if m:
        return int(m.group(1))
    return index + 1


def _max_cite_no(bib: dict | None) -> int:
    if not bib:
        return 0
    refs = bib.get("references") or []
    nums = [_cite_no_from_ref(r, i) for i, r in enumerate(refs)]
    return max(nums) if nums else 0


def check_mermaid_xychart_syntax(text: str) -> list[str]:
    """检查 xychart-beta 的 x-axis 是否对非数字标签加了引号。"""
    issues: list[str] = []
    for idx, block in enumerate(MERMAID_BLOCK.findall(text), start=1):
        if "xychart-beta" not in block.lower():
            continue
        m = XYCHART_XAXIS_BAD.search(block)
        if not m:
            continue
        labels = [p.strip() for p in m.group(1).split(",")]
        bad = [
            lb
            for lb in labels
            if lb and lb[0] not in "\"'" and not re.fullmatch(r"[\d.]+", lb)
        ]
        if bad:
            issues.append(
                f"Mermaid 图表 {idx}：x-axis 标签须加双引号（如「{bad[0]}」），否则导出无法渲染"
            )
    return issues


def check_placeholders(text: str) -> list[str]:
    issues = []
    for pat in PLACEHOLDER_PATTERNS:
        if re.search(pat, text, re.IGNORECASE):
            issues.append(f"发现占位符/未完成标记: 匹配 `{pat}`")
    return issues


def check_profile_body_mismatch(profile: str, total_chars: int) -> list[str]:
    issues = []
    if profile == "standard" and total_chars >= 25000:
        issues.append(
            f"报告约 {total_chars} 字，不得使用 standard 档位校验；"
            "请使用 --profile ultra 或 deep，并确保 run-profile.depth 一致"
        )
    if profile == "deep" and total_chars >= 40000:
        issues.append(
            f"报告约 {total_chars} 字，建议使用 ultra 档位与 chapter_status 验收"
        )
    return issues


def check_references_section(text: str, bib: dict | None) -> list[str]:
    issues = []
    if not re.search(r"^##+\s*参考文献", text, re.MULTILINE):
        issues.append("缺少「参考文献」章节")
        return issues
    ref_section = re.search(r"^##+\s*参考文献[\s\S]*$", text, re.MULTILINE)
    if ref_section and bib:
        refs = bib.get("references") or []
        if refs and not re.search(r"^\[1\]", ref_section.group(0), re.MULTILINE):
            issues.append("参考文献节未使用 [1] 序号格式（应运行 render_references.py）")
    return issues


def check_refs_in_body(text: str, bib: dict | None, profile: str) -> list[str]:
    issues = []
    cites = set(CITE_PATTERN.findall(text))
    legacy = set(REF_LEGACY_PATTERN.findall(text))
    if legacy:
        issues.append(f"正文仍使用旧格式 [REF###]（{len(legacy)} 处），应改为 [1] 纯数字")

    min_refs = 10 if profile == "deep" else 15 if profile == "ultra" else 3
    if profile in ("deep", "ultra") and len(cites) < min_refs:
        issues.append(f"正文 [n] 引用过少: {len(cites)} < {min_refs}")

    if bib and cites:
        max_no = _max_cite_no(bib)
        for c in cites:
            n = int(c)
            if n < 1 or (max_no > 0 and n > max_no):
                issues.append(f"正文引用 [{n}] 超出 bibliography 范围 (1–{max_no})")
    return issues


def check_bibliography_exists(report_id: str, profile: str) -> list[str]:
    if profile not in ("deep", "ultra") or not report_id:
        return []
    path = WORKSPACE / "sources" / report_id / "bibliography.yaml"
    if not path.exists():
        return [f"缺少 bibliography.yaml: {path}"]
    return []


def check_bibliography_quality(
    bib: dict | None,
    profile: str,
    report_type: str | None = None,
    report_id: str | None = None,
) -> list[str]:
    issues = []
    if not bib:
        return issues
    refs = bib.get("references") or []
    if not refs:
        issues.append("bibliography.yaml 中 references 为空")
        return issues

    rtype = report_type or (bib.get("report_type") if bib else None) or ""
    min_entries = 0
    min_ab_ratio = 0.7
    reject_frags = list(REJECTED_URL_FRAGMENTS)

    if rtype == "policy_argumentation":
        cfg = load_policy_harness(
            "policy_argumentation", resolve_policy_subtype(report_id) or None
        )
        dc = (cfg or {}).get("delivery_checks") or {}
        cite_rules = (cfg or {}).get("citation_rules") or {}
        if profile == "ultra":
            min_entries = int(dc.get("min_bibliography_entries_ultra") or 15)
        elif profile == "deep":
            min_entries = int(dc.get("min_bibliography_entries_deep") or 10)
        min_ab_ratio = float(dc.get("min_ab_tier_ratio") or 0.7)
        extra_reject = cite_rules.get("reject_url_fragments") or []
        reject_frags = list(dict.fromkeys(reject_frags + list(extra_reject)))
    elif profile == "ultra":
        min_entries = 15
    elif profile == "deep":
        min_entries = 10

    if min_entries and len(refs) < min_entries:
        issues.append(f"bibliography 条目不足: {len(refs)} < {min_entries}")

    ab_count = 0
    for r in refs:
        tier = (r.get("source_tier") or str(r.get("rating", ""))[:1] or "").upper()
        if tier in ("A", "B", "A+"):
            ab_count += 1
        url = (r.get("url") or "").lower()
        for frag in reject_frags:
            if frag in url:
                issues.append(f"D 级来源不应写入 bibliography: {r.get('id')} url 含 `{frag}`")
        if ref_url_required(r) and not (r.get("url") or "").strip():
            issues.append(f"缺少 url: {r.get('id')}（非军标/法规类须填写可访问链接）")

    if refs and profile in ("deep", "ultra") and ab_count / len(refs) < min_ab_ratio:
        pct = int(min_ab_ratio * 100)
        issues.append(f"A/B 级来源占比不足 {pct}%: {ab_count}/{len(refs)}")

    return issues


def check_heading_consistency(text: str) -> list[str]:
    issues = []
    h2s = H2_PATTERN.findall(text)
    if not h2s:
        return issues

    cn_num = sum(1 for h in h2s if re.match(r"^[一二三四五六七八九十]+、", h))
    digit_num = sum(1 for h in h2s if re.match(r"^\d+[\.、]", h))
    paren_num = sum(1 for h in h2s if re.match(r"^[（(][一二三四五六七八九十]+[）)]", h))

    if cn_num > 0 and digit_num > 0:
        issues.append(
            f"一级章标题格式混用: 「一、」类 {cn_num} 个, 数字类 {digit_num} 个"
        )
    if cn_num > 0 and paren_num > 0:
        issues.append(
            f"一级章标题格式混用: 「一、」类 {cn_num} 个, 括号类 {paren_num} 个"
        )
    return issues


def check_repetition(text: str, threshold: float = 0.85) -> list[str]:
    issues = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 80]
    seen: list[str] = []
    for p in paragraphs:
        norm = re.sub(r"\s+", "", p)
        for prev in seen:
            ratio = SequenceMatcher(None, norm, prev).ratio()
            if ratio >= threshold:
                snippet = p[:60].replace("\n", " ")
                issues.append(f"高度重复段落 (相似度 {ratio:.0%}): 「{snippet}…」")
                break
        seen.append(norm)
    return issues[:5]


def _normalize_title(t: str) -> str:
    return re.sub(r"\s+", "", t.strip())


def check_outline_alignment(text: str, report_id: str) -> list[str]:
    """比对报告 ## / ### 与用户 outline.yaml。"""
    issues = []
    outline = load_outline(report_id)
    if not outline:
        return issues

    expected_h2 = [ch.get("title", "") for ch in outline.get("chapters") or []]
    expected_h2 = [t for t in expected_h2 if t]
    if not expected_h2:
        return issues

    actual_h2 = H2_PATTERN.findall(text)
    # 排除参考文献
    actual_h2 = [h for h in actual_h2 if "参考文献" not in h]

    norm_expected = [_normalize_title(t) for t in expected_h2]
    norm_actual = [_normalize_title(t) for t in actual_h2]

    if len(norm_actual) < len(norm_expected):
        issues.append(
            f"一级章数量不足: 报告 {len(norm_actual)} 章 < 提纲 {len(norm_expected)} 章"
        )

    for i, exp in enumerate(norm_expected):
        if i >= len(norm_actual):
            issues.append(f"缺少提纲章节: {expected_h2[i]}")
            continue
        if norm_actual[i] != exp:
            issues.append(
                f"第 {i + 1} 章标题与提纲不一致: 报告「{actual_h2[i]}」≠ 提纲「{expected_h2[i]}」"
            )

    # 二级节：抽样检查每章 sections
    chapters_body = split_by_h2(text)
    by_title = {_normalize_title(t): body for t, body in chapters_body}
    for ch in outline.get("chapters") or []:
        title = ch.get("title", "")
        sections = ch.get("sections") or []
        if not title or not sections:
            continue
        body = by_title.get(_normalize_title(title), "")
        if not body:
            continue
        h3s = [_normalize_title(h) for h in H3_PATTERN.findall(body)]
        for sec in sections:
            ns = _normalize_title(sec)
            if ns and ns not in h3s:
                issues.append(f"章节「{title}」缺少二级节: {sec}")

    return issues


def _chapter_body_by_title(text: str, title: str) -> str:
    norm = _normalize_title(title)
    for t, body in split_by_h2(text):
        if _normalize_title(t) == norm:
            return body
    return ""


def check_chapter_packs_compliance(
    text: str, report_id: str, profile: str, report_type: str
) -> list[str]:
    issues = []
    if profile != "ultra" or not report_id:
        return issues

    packs = load_chapter_packs(report_id)
    if not packs:
        issues.append(f"ultra 缺少 chapter_packs.yaml")
        return issues

    policy_cfg = load_policy_harness("policy_argumentation", resolve_policy_subtype(report_id))
    dc = (policy_cfg or {}).get("delivery_checks") or {}
    min_cites = int(dc.get("min_cites_per_chapter") or 3)
    min_mech = int(dc.get("min_mechanisms_per_chapter") or 2)
    min_case = int(dc.get("min_case_or_standard_per_chapter") or 1)

    for ch in packs.get("chapters") or []:
        title = ch.get("title", ch.get("id", "?"))
        body = _chapter_body_by_title(text, title)
        if not body:
            issues.append(f"chapter_packs 对应章节在报告中未找到: {title}")
            continue

        cites = set(CITE_PATTERN.findall(body))
        if len(cites) < min_cites:
            issues.append(
                f"「{title}」正文引用不足: {len(cites)} < {min_cites}（chapter_packs）"
            )

        mech_heads = MECHANISM_HEADING_PATTERN.findall(body)
        mech_count = len(mech_heads)
        if mech_count < min_mech:
            # 回退：具名机制正则
            mech_count = len(
                re.findall(r"[\u4e00-\u9fff]{2,20}(制度|机制|办法|规范)", body)
            )
        if mech_count < min_mech:
            issues.append(
                f"「{title}」具名制度/机制不足: {mech_count} < {min_mech}"
            )

        if not CASE_STANDARD_PATTERN.search(body):
            issues.append(
                f"「{title}」缺少公开案例或标准锚点（须含案例/实践/GJB/条例等表述）"
            )

        pack_min = ch.get("min_ref_ids")
        if pack_min is not None and len(cites) < int(pack_min):
            issues.append(
                f"「{title}」未达任务包 min_ref_ids: {len(cites)} < {pack_min}"
            )

    return issues


def check_ultra_chapter_status(report_id: str, profile: str) -> list[str]:
    if profile != "ultra" or not report_id:
        return []
    status = load_chapter_status(report_id)
    if not status:
        return ["ultra 报告缺少 chapter_status.yaml"]

    chapters = status.get("chapters") or []
    if not chapters:
        return ["chapter_status.yaml 中 chapters 为空"]

    not_passed = [c.get("title", c.get("id")) for c in chapters if c.get("status") != "passed"]
    if not_passed:
        return [f"ultra 章节未全部 passed: {not_passed}"]

    prof = load_depth_profile("ultra") or {}
    section_chars = prof.get("section_chars") or [2500, 4000]
    section_min = int(section_chars[0]) if section_chars else 2500

    field_issues = []
    for c in chapters:
        title = c.get("title", c.get("id"))
        actual = c.get("actual_chars")
        if actual is not None and int(actual) < section_min:
            field_issues.append(
                f"「{title}」actual_chars={actual} < ultra 章节下限 {section_min}"
            )
        charts = c.get("tables_or_charts_count")
        if charts is not None and int(charts) < 1:
            field_issues.append(f"「{title}」tables_or_charts_count < 1")

    return field_issues


def load_policy_overrides(report_id: str | None) -> dict | None:
    """单报告个案规则：workspace/sources/<report_id>/policy-overrides.yaml"""
    if not report_id:
        return None
    path = WORKSPACE / "sources" / report_id / "policy-overrides.yaml"
    return load_yaml(path)


def load_policy_harness(report_type: str, subtype: str | None = None) -> dict | None:
    data = load_yaml(POLICY_HARNESS_PATH)
    if not data:
        return None
    base = (data.get("report_types") or {}).get(report_type)
    if not base:
        return None
    if not subtype:
        return dict(base)
    overlay = (data.get("subtypes") or {}).get(subtype)
    if not overlay:
        return dict(base)
    return _merge_policy_harness(dict(base), overlay)


def resolve_policy_subtype(report_id: str | None) -> str:
    """policy_argumentation 时按 industry_harness 选取 subtypes 叠加层。"""
    if not report_id:
        return ""
    key = resolve_industry_key("", report_id)
    data = load_yaml(POLICY_HARNESS_PATH) or {}
    if key and key in (data.get("subtypes") or {}):
        return key
    return ""


def _merge_policy_harness(base: dict, overlay: dict) -> dict:
    """合并 policy 基线与 subtype；列表去重拼接，字典浅合并。"""
    out = dict(base)
    for key, val in overlay.items():
        if key in ("extends", "label", "report_id"):
            continue
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            merged = dict(out[key])
            merged.update(val)
            out[key] = merged
        elif isinstance(val, list) and isinstance(out.get(key), list):
            seen: set[str] = set()
            combined: list = []
            for item in out[key] + val:
                sig = str(item)
                if sig not in seen:
                    seen.add(sig)
                    combined.append(item)
            out[key] = combined
        else:
            out[key] = val
    return out


def get_policy_writing_rules(report_id: str | None = None) -> list[str]:
    """供 run-profile 注入：policy 基线 + subtype 的 writing_rules。"""
    cfg = load_policy_harness("policy_argumentation", resolve_policy_subtype(report_id))
    if not cfg:
        return []
    return [str(r) for r in (cfg.get("writing_rules") or []) if r]


def collect_harness_writing_rules(
    report_type: str,
    industry_key: str,
    report_id: str | None = None,
) -> list[str]:
    """合并 industry-harness 与 policy-harness 的 writing_rules（去重保序）。"""
    ordered: list[str] = []
    seen: set[str] = set()
    ind = normalize_industry_key(industry_key) if industry_key else ""
    harness = load_industry_harness(ind) if ind else None
    for r in (harness or {}).get("writing_rules") or []:
        s = str(r).strip()
        if s and s not in seen:
            seen.add(s)
            ordered.append(s)
    if report_type == "policy_argumentation":
        for r in get_policy_writing_rules(report_id):
            if r not in seen:
                seen.add(r)
                ordered.append(r)
    return ordered


def load_industry_harness(industry_key: str) -> dict | None:
    key = normalize_industry_key(industry_key)
    if not key:
        return None
    data = load_yaml(INDUSTRY_HARNESS_PATH)
    if not data:
        return None
    return (data.get("profiles") or {}).get(key)


def load_industry_profile_metrics(industry_key: str) -> list[str]:
    key = normalize_industry_key(industry_key)
    if not key:
        return []
    data = load_yaml(INDUSTRY_PROFILES_PATH)
    if not data:
        return []
    prof = (data.get("profiles") or {}).get(key) or {}
    return list(prof.get("key_metrics") or [])


def check_policy_harness(
    text: str, report_type: str, profile: str, report_id: str | None = None
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if report_type != "policy_argumentation":
        return errors, warnings

    subtype = resolve_policy_subtype(report_id)
    cfg = load_policy_harness(report_type, subtype or None)
    overrides = load_policy_overrides(report_id)
    if cfg and overrides:
        cfg = _merge_policy_harness(cfg, overrides)
    tag = f"policy:{subtype}" if subtype else "policy"
    if not cfg:
        warnings.append("未找到 policy-harness.yaml 配置")
        return errors, warnings

    for term in cfg.get("forbidden_terms") or []:
        if term and term in text:
            errors.append(f"[{tag}] 禁用用语: 「{term}」")

    for term in cfg.get("off_topic_terms") or []:
        if term and term in text:
            errors.append(f"[{tag}] 偏题用语: 「{term}」")

    for pat in cfg.get("unsourced_stat_patterns") or []:
        if re.search(pat, text):
            errors.append(f"[{tag}] 疑似无来源成效数据: 匹配 `{pat}`")

    for item in cfg.get("phrase_repeat_limits") or []:
        phrase = item.get("phrase", "")
        max_c = int(item.get("max", 2))
        if not phrase:
            continue
        if item.get("regex"):
            count = len(re.findall(phrase, text))
        else:
            count = text.count(phrase)
        if count > max_c:
            errors.append(
                f"[{tag}] 表述重复超限: 「{phrase[:30]}…」出现 {count} 次 > {max_c}"
            )

    req = cfg.get("required_terms") or {}
    terms = req.get("terms") or []
    min_total = int(req.get("min_total") or 0)
    if terms and min_total > 0:
        hits = sum(text.count(t) for t in terms)
        if hits < min_total:
            errors.append(f"[{tag}] 论证锚点术语不足: 命中 {hits} 次 < {min_total}")

    sec = cfg.get("required_sections") or {}
    sec_terms = sec.get("terms") or []
    min_sec = int(sec.get("min_count") or 0)
    if sec_terms and min_sec > 0:
        covered = sum(1 for t in sec_terms if t in text)
        if covered < min_sec:
            errors.append(f"[{tag}] 主题覆盖不足: {covered}/{min_sec}")

    case_req = cfg.get("required_case_or_standard") or {}
    case_terms = case_req.get("terms") or []
    min_case = int(case_req.get("min_count") or 0)
    if case_terms and min_case > 0:
        covered_c = sum(1 for t in case_terms if t in text)
        if covered_c < min_case:
            warnings.append(f"[{tag}] 案例/标准锚点偏少: {covered_c}/{min_case}")

    cite_rules = cfg.get("citation_rules") or {}
    prefer = cite_rules.get("prefer_sources") or []
    if prefer and not any(p in text for p in prefer):
        warnings.append(f"[{tag}] 正文未见偏好来源类型（如 {prefer[0]} 等）")

    rdt = cite_rules.get("required_doc_types")
    if rdt and profile in ("deep", "ultra"):
        types = rdt.get("types") or []
        need = int(rdt.get("min_count") or 0)
        if types and need > 0:
            hit_types = sum(1 for t in types if t in text)
            if hit_types < need:
                errors.append(f"[{tag}] 法规/标准类引用不足: {hit_types} < {need}")

    dc = cfg.get("delivery_checks") or {}
    if profile in ("deep", "ultra"):
        kw = cfg.get("policy_chapter_keywords") or []
        for k in kw:
            if k not in text:
                errors.append(f"[{tag}] 缺少专题关键词: {k}")

        cite_key = (
            "min_citations_in_body_ultra"
            if profile == "ultra"
            else "min_citations_in_body_deep"
        )
        min_cite = dc.get(cite_key) or dc.get("min_citations_in_body")
        if min_cite:
            cite_count = len(set(CITE_PATTERN.findall(text)))
            if cite_count < int(min_cite):
                errors.append(
                    f"[{tag}] 正文引用数不足: {cite_count} < {min_cite}"
                )

        mech_key = (
            "min_named_mechanisms_ultra"
            if profile == "ultra"
            else "min_named_mechanisms_deep"
        )
        min_mech = dc.get(mech_key)
        pattern = dc.get("mechanism_pattern")
        if min_mech and pattern:
            found = len(re.findall(pattern, text))
            if found < int(min_mech):
                errors.append(
                    f"[{tag}] 具名制度/机制不足: {found} < {min_mech}"
                )

    return errors, warnings


def check_industry_harness(
    text: str, industry_key: str, profile: str
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    harness = load_industry_harness(industry_key)
    canonical = normalize_industry_key(industry_key) or industry_key
    if not harness:
        warnings.append(f"未找到行业 harness 配置: {industry_key}")
        return errors, warnings

    for term in harness.get("forbidden_terms") or []:
        if term.strip() and term in text:
            errors.append(f"[{canonical}] 禁用用语: 「{term}」")

    req = harness.get("required_terms") or {}
    terms = req.get("terms") or []
    min_total = int(req.get("min_total") or 0)
    if terms and min_total > 0:
        hits = sum(text.count(t) for t in terms)
        if hits < min_total:
            errors.append(
                f"[{canonical}] 领域术语不足: 命中 {hits} 次 < {min_total}"
            )

    sec = harness.get("required_sections") or {}
    sec_terms = sec.get("terms") or []
    min_sec = int(sec.get("min_count") or 0)
    if sec_terms and min_sec > 0:
        covered = sum(1 for t in sec_terms if t in text)
        if covered < min_sec:
            errors.append(
                f"[{canonical}] 主题覆盖不足: {covered}/{min_sec}"
            )

    met = harness.get("required_metrics") or {}
    min_met = int(met.get("min_count") or 0)
    if min_met > 0 and met.get("from_profile"):
        metrics = load_industry_profile_metrics(industry_key)
        covered_m = sum(1 for m in metrics if m in text)
        if covered_m < min_met:
            warnings.append(
                f"[{canonical}] 关键指标覆盖偏少: {covered_m}/{min_met}"
            )

    dc = harness.get("delivery_checks") or {}
    min_cite = dc.get("min_citations_in_body")
    if min_cite and profile in ("deep", "ultra"):
        cite_count = len(set(CITE_PATTERN.findall(text)))
        if cite_count < int(min_cite):
            errors.append(
                f"[{canonical}] 行业要求引用数不足: {cite_count} < {min_cite}"
            )

    min_mech = dc.get("min_named_mechanisms")
    pattern = dc.get("mechanism_pattern")
    if min_mech and pattern:
        found = len(re.findall(pattern, text))
        if found < int(min_mech):
            errors.append(
                f"[{canonical}] 具名制度/机制不足: {found} < {min_mech}"
            )

    cite_rules = harness.get("citation_rules") or {}
    rdt = cite_rules.get("required_doc_types")
    if rdt:
        types = rdt.get("types") or []
        need = int(rdt.get("min_count") or 0)
        if types and need > 0:
            hit_types = sum(1 for t in types if t in text)
            if hit_types < need:
                errors.append(
                    f"[{canonical}] 法规/标准类引用不足: {hit_types} < {need}"
                )

    return errors, warnings


def run_checks(
    md_path: Path,
    report_id: str | None,
    profile: str,
    industry_key: str | None = None,
    report_type: str | None = None,
    *,
    strict_warnings: bool = False,
) -> tuple[list[str], list[str]]:
    if not md_path.exists():
        return [f"文件不存在: {md_path}"], []

    text = md_path.read_text(encoding="utf-8")
    errors: list[str] = []
    warnings: list[str] = []
    rid = report_id or ""
    rtype = report_type or resolve_report_type(rid or None)

    total_chars = count_body_chars(text)
    errors.extend(check_profile_body_mismatch(profile, total_chars))
    errors.extend(check_placeholders(text))
    errors.extend(check_mermaid_xychart_syntax(text))

    if profile in ("deep", "ultra"):
        errors.extend(check_bibliography_exists(rid, profile))

    bib = load_bibliography(rid) if rid else None
    errors.extend(check_bibliography_quality(bib, profile, rtype, rid or None))

    if profile in ("deep", "ultra"):
        errors.extend(check_references_section(text, bib))
        errors.extend(check_refs_in_body(text, bib, profile))

    warnings.extend(check_heading_consistency(text))
    rep = check_repetition(text)
    if strict_warnings:
        errors.extend(rep)
    else:
        warnings.extend(rep)

    if profile == "ultra":
        errors.extend(check_ultra_chapter_status(rid, profile))
        errors.extend(check_chapter_packs_compliance(text, rid, profile, rtype))

    if rid:
        errors.extend(check_outline_alignment(text, rid))

    pol_err, pol_warn = check_policy_harness(text, rtype, profile, rid or None)
    errors.extend(pol_err)
    warnings.extend(pol_warn)

    if industry_key:
        ind_err, ind_warn = check_industry_harness(text, industry_key, profile)
        errors.extend(ind_err)
        warnings.extend(ind_warn)

    return errors, warnings


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

EXIT_OK = 0
EXIT_FAIL = 2
EXIT_FILE_NOT_FOUND = 1


def main(argv: list[str] | None = None) -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="报告交付质量校验")
    parser.add_argument("md_file", help="Markdown 报告路径")
    parser.add_argument("--report-id", default="", help="report_id")
    parser.add_argument(
        "--profile",
        choices=["brief", "standard", "deep", "ultra"],
        default=None,
        help="档位；缺省从 run-profile.yaml 或 report-state 读取",
    )
    parser.add_argument(
        "--state-depth",
        default="",
        help="report-state.json 中的 depth（state_manager 传入）",
    )
    parser.add_argument("--industry", default="", help="行业 harness key")
    parser.add_argument("--strict-warnings", action="store_true")
    args = parser.parse_args(argv)

    md_path = Path(args.md_file)
    if not md_path.is_absolute():
        alt = find_project_root() / md_path
        if alt.exists():
            md_path = alt

    if not md_path.exists():
        import sys as _sys
        print(f"[ERROR] 文件不存在: {md_path}", file=_sys.stderr)
        _sys.exit(EXIT_FILE_NOT_FOUND)

    rid = args.report_id or ""
    profile = resolve_effective_profile(
        args.profile,
        args.state_depth or None,
        rid or None,
    )
    industry_key = resolve_industry_key(args.industry.strip(), rid or None)
    report_type = resolve_report_type(rid or None)

    errors, warnings = run_checks(
        md_path,
        rid or None,
        profile,
        industry_key or None,
        report_type,
        strict_warnings=args.strict_warnings,
    )

    print(f"文件: {md_path}")
    print(f"档位: {profile}")
    if rid:
        print(f"report_id: {rid}")
    print(f"report_type: {report_type}")
    if industry_key:
        print(f"行业 harness: {industry_key}")

    if warnings:
        print("\n[WARN]")
        for w in warnings:
            print(f"  - {w}")

    if errors:
        print("\n[FAIL]")
        for e in errors:
            print(f"  - {e}")
        import sys as _sys
        _sys.exit(EXIT_FAIL)

    if args.strict_warnings and warnings:
        import sys as _sys
        _sys.exit(EXIT_FAIL)

    print("\n[OK] 质量校验通过")
    import sys as _sys
    _sys.exit(EXIT_OK)


def run_checks_subprocess_compatible(
    md_path: Path,
    report_id: str,
    profile: str | None,
    industry: str | None,
    strict_warnings: bool,
) -> int:
    """返回进程退出码 0/2。"""
    prof = resolve_effective_profile(profile)
    ind = resolve_industry_key(industry or "", report_id or None)
    rtype = resolve_report_type(report_id or None)
    errors, warnings = run_checks(
        md_path,
        report_id or None,
        prof,
        ind or None,
        rtype,
        strict_warnings=strict_warnings,
    )
    if warnings:
        for w in warnings:
            print(f"[WARN] {w}", flush=True)
    if errors:
        for e in errors:
            print(f"[FAIL] {e}", flush=True)
        return 2
    return 0


if __name__ == "__main__":
    main()
