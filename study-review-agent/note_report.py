"""核对笔记出处，并生成可读的学习复盘。"""

import re
from dataclasses import dataclass

from note_classification import NoteAnalysis
from review_notes import NoteRecord


_SENTENCE = re.compile(r"[^。！？!?；;\n]+")
_PLANNED_FIX = re.compile(
    r"^\s*(?:[-*]\s+)?(?:我)?(?:还|之后|下一步)?(?:准备|打算|想试|计划试|尚未|还没|还未)"
    r"|[，,]\s*(?:目前|暂时)?(?:尚未|还没|还未)(?:改|试|执行|验证|做)$"
)


@dataclass(frozen=True)
class VerifiedQuote:
    file: str
    line: int
    text: str


@dataclass(frozen=True)
class ReviewEntry:
    summary: str
    source: VerifiedQuote
    fix: VerifiedQuote | None = None


@dataclass(frozen=True)
class NotesReport:
    progress: list[ReviewEntry]
    issues: list[ReviewEntry]
    advice: str | None
    rejected_issues: int

    def to_markdown(self) -> str:
        progress: list[str] = []
        for entry in self.progress:
            progress.extend([f"- {entry.summary}", *_source_lines(entry.source)])

        issues: list[str] = []
        for entry in self.issues:
            issues.extend([f"- {entry.summary}", *_source_lines(entry.source)])
            if entry.fix is None:
                issues.extend(["", "  修正记录：未找到可核对的原文。"])
            else:
                issues.extend(["", "  修正记录：", *_source_lines(entry.fix)])

        lines = [
            "# 学习复盘",
            "",
            "## 学习进展",
            *(progress or ["未找到可核对的学习进展。"]),
            "",
            "## 实际遇到的问题",
            *(issues or ["暂无可核对的实际错误。"]),
        ]
        if self.rejected_issues:
            lines.extend(["", f"另有 {self.rejected_issues} 条候选问题无法核对出处，已省略。"])
        lines.extend(["", "## 下一步建议", f"- {self.advice}" if self.advice else "暂无建议。"])
        return "\n".join(lines)


def _verify_quote(
    sources: dict[int, NoteRecord], source_id: int, quote: str, *, for_fix: bool = False,
) -> VerifiedQuote | None:
    source = sources.get(source_id)
    if source is None or not quote.strip():
        return None

    text = source["text"]
    offset = text.find(quote)
    if offset < 0:
        # 模型偶尔会把随原文发送的编号也抄进引文。
        quote = quote.removeprefix(f"[{source_id}] ")
        if not quote.strip():
            return None
        offset = text.find(quote)
    if offset < 0:
        return None

    # 当同一句引文跨行重复，无法确定对应哪一行，不能默认使用第一处。
    next_line = text.find("\n", offset)
    if next_line >= 0 and text.find(quote, next_line + 1) >= 0:
        return None

    # 同时检查引文所在的原句，避免只截出计划中的动作来当作已尝试的修正。
    if for_fix and any(
        _PLANNED_FIX.search(sentence.group().rstrip())
        for sentence in _SENTENCE.finditer(text)
        if sentence.start() < offset + len(quote) and sentence.end() > offset
    ):
        return None

    line = source["line"] + text.count("\n", 0, offset)
    return VerifiedQuote(source["file"], line, quote)


def _source_lines(quote: VerifiedQuote) -> list[str]:
    return [
        "",
        f"  来源：{quote.file} 第 {quote.line} 行",
        "",
        *(f"  > {line}" for line in quote.text.split("\n")),
    ]


def build_notes_report(records: list[NoteRecord], analysis: NoteAnalysis) -> NotesReport:
    """核对出处，得到可用于网页展示和 Markdown 导出的复盘。"""
    sources = {record["id"]: record for record in records}
    progress: list[ReviewEntry] = []
    observations: list[tuple[int, str, str | None]] = [
        (activity.source_id, activity.quote, activity.activity)
        for activity in analysis.completed
    ]
    observations.extend(
        (event.source_id, event.quote, event.issue)
        for event in analysis.events if event.kind == "observation"
    )
    seen: set[VerifiedQuote] = set()
    for source_id, excerpt, summary in observations:
        quote = _verify_quote(sources, source_id, excerpt)
        if quote is not None and quote not in seen:
            seen.add(quote)
            progress.append(ReviewEntry(summary or quote.text, quote))

    issues: list[ReviewEntry] = []
    rejected = 0
    for event in analysis.events:
        if event.kind != "actual_error":
            continue
        quote = _verify_quote(sources, event.source_id, event.quote)
        if quote is None:
            rejected += 1
            continue

        fix = _verify_quote(sources, event.source_id, event.fix_quote or "", for_fix=True)
        issues.append(ReviewEntry(event.issue or quote.text, quote, fix))

    advice = analysis.next if progress or issues else None
    return NotesReport(progress, issues, advice, rejected)


def render_notes_report(records: list[NoteRecord], analysis: NoteAnalysis) -> str:
    """将核对后的复盘导出为 Markdown。"""
    return build_notes_report(records, analysis).to_markdown()
