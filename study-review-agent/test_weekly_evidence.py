# -*- coding: utf-8 -*-
"""用临时 Git 仓库验证周报证据的日期边界、来源和分类。"""

import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import review_agent
from weekly_evidence import read_weekly_evidence


def git(repo: Path, *args: str, dated: datetime | None = None) -> str:
    env = os.environ.copy()
    if dated is not None:
        env.update(GIT_AUTHOR_DATE=dated.isoformat(), GIT_COMMITTER_DATE=dated.isoformat())
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True,
        encoding="utf-8", env=env, timeout=15,
    ).stdout.strip()


def write(repo: Path, source: str, content: str) -> None:
    path = repo / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def record(repo: Path, dated: datetime, message: str) -> str:
    git(repo, "add", "--all")
    git(
        repo, "-c", "user.name=Weekly Test", "-c", "user.email=weekly@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", message, dated=dated,
    )
    return git(repo, "rev-parse", "HEAD")


def has(items: list[dict[str, str]], file: str, text: str) -> bool:
    return any(item["file"] == file and text in item["text"] for item in items)


def check_weekly_evidence(repo: Path) -> None:
    git(repo, "init", "--quiet")
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    boundary = datetime(2026, 11, 8, tzinfo=timezone.utc)
    end = datetime(2026, 11, 15, tzinfo=timezone.utc)
    sql = "sql/事务验证.sql"
    algo = "algo/two_pointers.py"
    notes = "notes/周报学习.md"

    baseline = "-- 踩坑：上周把空值写成了字符串。\nSELECT 1;\n"
    write(repo, sql, baseline)
    record(repo, start, "上周练习")

    write(
        repo, sql, baseline
        + "\n-- 选做：故意写入越界成绩，预期报错 1644。\n"
        "UPDATE grades SET grade = 101;\n"
        "-- 观察：预期报错 1644 后，表里的成绩没有变化。\n"
        "-- 观察：回滚后查询到修改前的成绩。\n"
        "-- 观察：我最初在同层 WHERE 使用 rn 报错，改为在外层筛选后通过。\n"
        "-- 踩坑：漏写事务开启语句，更新直接提交了。\n",
    )
    write(repo, algo, "# 自述：双指针交换后仍需检查当前元素。\n")
    first_revision = record(repo, boundary, "本周新增 SQL 和算法观察")

    write(
        repo, notes,
        "**自述 本周观察** ✅\n先验证模型读取的引用，再核对结论。\n"
        "**自述 2 —— 上次答错，这次答对** ✅\n本次逐项核对边界，结果符合预期。\n",
    )
    record(repo, end, "下周新增笔记")

    write(repo, notes, "**自述 尚未提交的观察** ✅\n这条笔记留在暂存区。\n")
    git(repo, "add", "--", notes)
    write(repo, sql, "-- 踩坑：工作区未提交的改动。\n")

    first = read_weekly_evidence(repo, start, boundary)
    assert not first.get("error"), first
    assert has(first["observations"], sql, "回滚后查询到修改前的成绩"), first
    assert has(first["observations"], algo, "双指针交换后仍需检查当前元素"), first
    assert has(first["pitfalls"], sql, "漏写事务开启语句"), first
    assert has(first["pitfalls"], sql, "在同层 WHERE 使用 rn 报错"), first
    assert all(
        term not in item["text"]
        for item in first["pitfalls"]
        for term in ("上周把空值", "预期报错", "工作区未提交")
    ), first
    assert all(item["file"] != notes for item in first["observations"]), first
    assert read_weekly_evidence(repo, start, boundary, revision=first_revision) == first

    second = read_weekly_evidence(repo, boundary, end)
    assert not second.get("error"), second
    assert has(second["observations"], notes, "先验证模型读取的引用"), second
    assert has(second["observations"], notes, "本次逐项核对边界"), second
    assert all(item["file"] == notes for item in second["observations"]), second
    assert all("暂存区" not in item["text"] for item in second["observations"]), second
    assert second["pitfalls"] == [], second
    assert read_weekly_evidence(repo, boundary, end, revision=first_revision) == {
        "observations": [], "pitfalls": [],
    }


def check_empty_report_sections() -> None:
    progress = "本周学习进度。"
    stale_pitfall = "上期的踩坑。"
    unsupported_advice = "没有来源的学习建议。"
    portfolio = "作品集素材。"
    sections = (progress, stale_pitfall, unsupported_advice, portfolio)
    model_report = "\n\n".join(
        f"{header}\n\n{section}" for header, section in zip(review_agent.SECTION_HEADERS, sections)
    )
    context = review_agent.empty_context()
    with patch.object(review_agent, "call_llm", return_value=(model_report, {"input": 1, "output": 1})):
        empty, _ = review_agent.generate_report(None, {}, context, [])
        context["weekly_evidence"]["error"] = "读取提交失败"
        unavailable, _ = review_agent.generate_report(None, {}, context, [])
    assert review_agent.NO_PITFALLS in empty, empty
    assert review_agent.EVIDENCE_UNAVAILABLE in unavailable, unavailable
    assert review_agent.NO_PITFALLS not in unavailable, unavailable
    for report in (empty, unavailable):
        assert review_agent.NO_ADVICE in report, report
        assert stale_pitfall not in report and unsupported_advice not in report, report
        assert progress in report and portfolio in report, report


def check_advice_limit() -> None:
    context = review_agent.empty_context()
    context["git_log"]["commits"] = ["2026-11-08|验证事务回滚"]
    sections = (
        "本周练习了事务。",
        "旧的踩坑。",
        "建议如下：\n- - 更新分数后回滚。验收：查到原分数。\n2. 更新分数后提交。验收：查到新分数。\n- 另写一条回滚练习。验收：原分数保留。",
        "事务练习。",
    )
    model_report = "\n\n".join(
        f"{header}\n\n{section}" for header, section in zip(review_agent.SECTION_HEADERS, sections)
    )
    first_attempt = model_report.replace(sections[2], "以后继续多练。")
    stats = []
    with patch.object(
        review_agent,
        "call_llm",
        side_effect=[
            (first_attempt, {"input": 1, "output": 1}),
            (model_report, {"input": 1, "output": 1}),
        ],
    ) as model:
        report, tokens = review_agent.generate_report(None, {}, context, stats)
    assert model.call_count == 2 and tokens == {"input": 2, "output": 2}
    assert stats[0]["retry"] and stats[0]["issues"]
    advice = review_agent.report_section(report, review_agent.SECTION_HEADERS[2])
    assert advice is not None
    assert advice.group(1).strip() == "- 更新分数后回滚。验收：查到原分数。\n- 更新分数后提交。验收：查到新分数。", report


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="weekly_evidence_") as temp:
        check_weekly_evidence(Path(temp))
    print("✅ 周报证据按已提交版本和日期筛选，并区分观察、真实踩坑与预期报错")
    check_empty_report_sections()
    print("✅ 无证据或读取失败时，周报保留对应说明")
    check_advice_limit()
    print("✅ 学习建议保留最多两项并规范列表格式")
