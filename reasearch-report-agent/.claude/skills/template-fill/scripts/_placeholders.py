"""
占位符识别与 docx 段落/单元格遍历的共享工具。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, List, Tuple

from docx.document import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph


@dataclass
class MatchSpan:
    """占位符匹配结果。"""
    pattern_type: str
    raw: str
    start: int
    end: int


# 占位符正则（按优先级排列，避免短 pattern 误匹配）
PLACEHOLDER_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("mustache", re.compile(r"\{\{[^{}]+\}\}")),
    ("dollar", re.compile(r"\$\{[^{}]+\}")),
    ("bracket_cn", re.compile(r"【[^】]+】")),
    (
        "bracket_en_hint",
        re.compile(r"\[(?:填写|待填写|待填|TBD|TODO)[^\]]*\]", re.IGNORECASE),
    ),
    # 通用英文/中文方括号占位符。允许非字母开头（如 [2024_数据]），
    # 但排除纯数字内容（如 [123]），因为那更可能是正文引用而非待填项。
    # 后过滤：匹配后再检查内容是否为纯数字。
    ("bracket_en", re.compile(r"\[[^\]]{1,51}\]")),
]

# 纯数字正则，用于 bracket_en 后过滤
_PURELY_NUMERIC = re.compile(r"^\d+$")


def extract_label(raw: str, pattern_type: str) -> str:
    """从占位符原文提取语义标签。"""
    if pattern_type == "mustache":
        return raw[2:-2].strip()
    if pattern_type == "dollar":
        return raw[2:-1].strip()
    if pattern_type == "bracket_cn":
        return raw[1:-1].strip()
    if pattern_type.startswith("bracket_en"):
        inner = raw[1:-1].strip()
        for prefix in ("填写", "待填写", "待填", "TBD", "TODO"):
            if inner.upper().startswith(prefix.upper()):
                inner = inner[len(prefix) :].strip()
                break
        return inner or raw
    return raw


def find_placeholders(text: str) -> List[MatchSpan]:
    """在文本中查找所有占位符，去重重叠区间。

    去重策略：当两个 pattern 匹配到重叠区间时，保留更长的匹配（更具体）。
    例如 bracket_en_hint 匹配了 [填写公司名称]，bracket_en 又匹配了 [公司名称]，
    则只保留较长的 [填写公司名称]。
    当两个匹配完全相同时（同文本、同区间），后添加的会被跳过。
    """
    if not text:
        return []

    candidates: List[MatchSpan] = []
    for pattern_type, pattern in PLACEHOLDER_PATTERNS:
        for m in pattern.finditer(text):
            raw = m.group(0)
            # bracket_en 后过滤：排除纯数字内容
            if pattern_type == "bracket_en":
                inner = raw[1:-1].strip()
                if _PURELY_NUMERIC.match(inner):
                    continue
            candidates.append(
                MatchSpan(
                    pattern_type=pattern_type,
                    raw=raw,
                    start=m.start(),
                    end=m.end(),
                )
            )

    candidates.sort(key=lambda x: (x.start, -(x.end - x.start)))
    selected: List[MatchSpan] = []
    for cand in candidates:
        if any(
            cand.start >= s.start and cand.end <= s.end and cand.raw != s.raw
            for s in selected
        ):
            continue
        selected.append(cand)
    return selected


def iter_block_items(parent) -> Iterator[Paragraph | Table]:
    """遍历文档或单元格中的段落与表格块。"""
    if isinstance(parent, Document):
        parent_elm = parent.element.body
        doc = parent
    else:
        parent_elm = parent._element
        doc = parent.part.document

    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, doc)
        elif child.tag == qn("w:tbl"):
            yield Table(child, doc)


def _locate_placeholder_runs(
    paragraph: Paragraph, placeholder_start: int, placeholder_end: int
) -> tuple[int, int, int, int] | None:
    """返回占位符起止所在的 run 索引及 run 内偏移 (first_idx, first_off, last_idx, last_off)。"""
    current_pos = 0
    first_run_idx = -1
    last_run_idx = -1
    first_run_inner_start = 0
    last_run_inner_end = 0

    for i, run in enumerate(paragraph.runs):
        run_len = len(run.text)
        run_start = current_pos
        run_end = current_pos + run_len
        if run_start <= placeholder_start < run_end and first_run_idx == -1:
            first_run_idx = i
            first_run_inner_start = placeholder_start - run_start
        if run_start < placeholder_end <= run_end or (
            run_start < placeholder_end and run_end >= placeholder_end
        ):
            last_run_idx = i
            last_run_inner_end = placeholder_end - run_start
            break
        current_pos += run_len

    if first_run_idx < 0 or last_run_idx < 0:
        return None
    return first_run_idx, first_run_inner_start, last_run_idx, last_run_inner_end


def replace_in_paragraph(paragraph: Paragraph, old: str, new: str) -> bool:
    """在段落中替换占位符，保留各 run 原有字体/加粗等局部格式（与模板一致）。"""
    full = paragraph.text
    if old not in full:
        return False

    # 占位符完整位于同一 run：只改该 run 文本，样式不变。
    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new, 1)
            return True

    # 占位符被 Word 拆到多个 run：仅在占位符区间写入新值，
    # 占位符前的 run 与占位符后的 run 各自保留原样式。
    placeholder_start = full.find(old)
    placeholder_end = placeholder_start + len(old)
    located = _locate_placeholder_runs(paragraph, placeholder_start, placeholder_end)
    if located is None:
        if not paragraph.runs:
            return False
        paragraph.runs[0].text = full.replace(old, new, 1)
        for run in paragraph.runs[1:]:
            run.text = ""
        return True

    first_run_idx, first_off, last_run_idx, last_off = located
    first_run = paragraph.runs[first_run_idx]
    last_run = paragraph.runs[last_run_idx]

    if first_run_idx == last_run_idx:
        first_run.text = first_run.text[:first_off] + new + first_run.text[last_off:]
        return True

    first_run.text = first_run.text[:first_off] + new
    last_run.text = last_run.text[last_off:]
    for run in paragraph.runs[first_run_idx + 1 : last_run_idx]:
        run.text = ""
    return True
