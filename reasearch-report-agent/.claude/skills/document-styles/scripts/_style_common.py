"""
document-styles 共享常量与验证工具。

模仿 template-fill/scripts/_placeholders.py 的辅助模块模式。
"""

from __future__ import annotations

import re
from pathlib import Path

# ── 退出代码 ──────────────────────────────────────────────────────────

EXIT_SUCCESS = 0
EXIT_EMPTY_PROFILE = 0  # 成功但空画像
EXIT_FILE_NOT_FOUND = 1
EXIT_PASSWORD_PROTECTED = 2
EXIT_UNSUPPORTED_FORMAT = 3
EXIT_CORRUPTED_FILE = 89
EXIT_INTERNAL_ERROR = 99

# ── 路径工具 ──────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent  # scripts/
SKILL_DIR = SCRIPT_DIR.parent                 # document-styles/


def find_claude_root() -> Path:
    """定位 .claude 目录（从 skills/document-styles/scripts/ 向上 3 级）。"""
    candidate = SKILL_DIR.parent.parent  # skills/ → .claude/
    if candidate.name == ".claude" and candidate.is_dir():
        return candidate
    # 回退：向上遍历
    current = candidate
    for _ in range(10):
        if current.name == ".claude" and (current / "agents").exists():
            return current
        if current.parent == current:
            break
        current = current.parent
    return candidate


def find_workspace_root(claude_root: Path | None = None) -> Path:
    """定位 workspace/ 目录（.claude 的父级下的 workspace/）。"""
    if claude_root is None:
        claude_root = find_claude_root()
    return claude_root.parent / "workspace"


# ── 元信息字段正则 ────────────────────────────────────────────────────

METADATA_PATTERNS: dict[str, re.Pattern] = {
    "编制单位": re.compile(
        r"(?:编制单位|编写单位|出具单位|报告单位|委托单位)[：:]\s*(.+)"
    ),
    "数据截止": re.compile(
        r"(?:数据截止|截至日期|数据截至|截止日期|报告期)[：:]\s*([\d年月日\d\-/\.]+)"
    ),
    "密级": re.compile(
        r"(?:密级|秘密等级|保密级别|密秘等级)[：:]\s*(.+)"
    ),
    "编号": re.compile(
        r"(?:报告编号|编号|文档编号|文件编号)[：:]\s*(.+)"
    ),
    "作者": re.compile(
        r"(?:作者|撰写人|分析师|研究员)[：:]\s*(.+)"
    ),
}


# ── 行业关键词映射 ────────────────────────────────────────────────────

INDUSTRY_KEYWORDS: dict[str, list[str]] = {
    "新能源": ["光伏", "储能", "风电", "锂电", "新能源", "可再生能源", "动力电池",
               "氢能", "碳中和", "碳达峰", "能源转型"],
    "医疗健康": ["创新药", "医疗器械", "临床", "管线", "FDA", "NMPA", "仿制药",
                  "生物医药", "CXO", "靶点"],
    "金融": ["监管", "资产", "利差", "风险敞口", "不良率", "资本充足率",
             "理财", "保险", "证券", "信托"],
    "科技": ["AI", "人工智能", "大模型", "SaaS", "云计算", "芯片", "半导体",
             "算法", "算力", "数据要素"],
    "消费": ["零售", "电商", "消费品", "品牌", "渠道", "GMV", "客单价",
             "复购率", "下沉市场", "私域"],
    "制造": ["智能制造", "工业互联网", "自动化", "产能", "供应链", "专精特新",
             "数控", "工业4.0"],
    "房地产": ["房地产", "楼市", "商品房", "土拍", "去化", "房企", "物业",
                "商业地产", "保障房"],
}


def infer_industry_from_keywords(text: str) -> list[dict]:
    """扫描文本中的行业关键词，返回匹配结果列表。

    返回格式：[{"industry": "新能源", "matched_keywords": ["光伏", "储能"], "score": 2}, ...]
    """
    results: list[dict] = []
    for industry, keywords in INDUSTRY_KEYWORDS.items():
        matched = [kw for kw in keywords if kw in text]
        if matched:
            results.append({
                "industry": industry,
                "matched_keywords": matched,
                "score": len(matched),
            })
    results.sort(key=lambda x: x["score"], reverse=True)
    return results


# ── styles.md 验证 ────────────────────────────────────────────────────

def validate_styles_md(data: dict) -> list[str]:
    """验证 styles.md 数据结构，返回警告列表。"""
    warnings: list[str] = []
    if data.get("profile_status") != "generated":
        return ["profile_status 不是 generated，画像无效"]

    dp = data.get("document_profile")
    if not dp:
        return ["document_profile 为空"]

    outline = dp.get("structure", {}).get("outline", [])
    if not outline:
        warnings.append("structure.outline 为空 — 无法参与结构决策")

    visual = dp.get("visual", {})
    if not visual.get("fonts"):
        warnings.append("visual.fonts 缺失 — 导出时无法匹配字体")

    tone = dp.get("tone", {})
    if not tone.get("sentence_stats"):
        warnings.append("tone.sentence_stats 缺失，基调统计不可用")

    return warnings


# ── applied-style.yaml 验证 ───────────────────────────────────────────

def validate_applied_style(data: dict) -> list[str]:
    """验证 applied-style.yaml 数据结构，返回警告列表。"""
    warnings: list[str] = []
    if data.get("profile_status") != "generated":
        return ["profile_status 不是 generated，约束无效"]

    sc = data.get("structure_constraints", {})
    outline = sc.get("outline", [])
    if not outline:
        warnings.append("structure_constraints.outline 为空")

    tc = data.get("tone_constraints", {})
    if not tc.get("sentence_length") and tc.get("conclusion_first") is None:
        warnings.append("tone_constraints 缺少有效约束")

    pc = data.get("presentation_constraints", {})
    if not pc.get("table_density") and not pc.get("list_usage"):
        warnings.append("presentation_constraints 缺少有效约束")

    return warnings


# ── 句子统计工具 ──────────────────────────────────────────────────────

CJK_SENTENCE_END = re.compile(r"[。！？\?!\n]{1,2}")


def split_sentences(text: str) -> list[str]:
    """将文本拆分为句子（中英文通用）。"""
    raw = CJK_SENTENCE_END.split(text)
    return [s.strip() for s in raw if len(s.strip()) > 1]


def compute_sentence_stats(text: str) -> dict:
    """计算句子统计：总数、平均长度、长度分布。"""
    sentences = split_sentences(text)
    if not sentences:
        return {
            "total_sentences": 0,
            "avg_sentence_length_chars": 0,
            "sentence_length_distribution": {},
        }
    lengths = [len(s) for s in sentences]
    avg = sum(lengths) / len(lengths)
    short = sum(1 for l in lengths if l < 20)
    medium = sum(1 for l in lengths if 20 <= l < 50)
    long_ = sum(1 for l in lengths if l >= 50)
    total = len(lengths)
    return {
        "total_sentences": total,
        "avg_sentence_length_chars": round(avg, 1),
        "sentence_length_distribution": {
            "short": f"{short / total * 100:.0f}%",
            "medium": f"{medium / total * 100:.0f}%",
            "long": f"{long_ / total * 100:.0f}%",
        },
    }


def compute_paragraph_stats(paragraphs: list[str]) -> dict:
    """计算段落统计。"""
    if not paragraphs:
        return {"total_paragraphs": 0, "avg_paragraph_length_chars": 0}
    lengths = [len(p) for p in paragraphs]
    return {
        "total_paragraphs": len(paragraphs),
        "avg_paragraph_length_chars": round(sum(lengths) / len(lengths), 1),
    }
