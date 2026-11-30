# -*- coding: utf-8 -*-
"""从指定提交可达的周内 Git 补丁中提取学习观察和实踩问题。"""

import re
import subprocess
from datetime import datetime
from pathlib import Path, PurePosixPath


_SCOPE = (
    "sql/", "algo/", "notes/",
    ":(glob)stage*/exercises/**", ":(glob)stage*/notes/**",
)
_ALLOWED = re.compile(
    r"(?:sql/|algo/|notes/|stage[^/]*/(?:exercises|notes)/).+\.(?:md|py|sql)$",
    re.IGNORECASE,
)
_NOTE = re.compile(
    r"^(?P<label>错误与修正|踩坑(?:记录)?|易错点|错因|观察|自述|复盘)"
    r"(?:[（(][^）)]*[）)])?\s*[:：]\s*(?P<body>.*)$"
)
_HEADING = re.compile(r"^(?:错误与修正|踩坑(?:记录)?|易错点|错因|观察|自述|复盘)$")
_BAD_REVIEW = re.compile(r"答非所问|举错例|答错|没答|需重答|半对|❌")
_RECORDED_ERROR = re.compile(
    r"(?:我原来|我最初|最初|一开始|起初|第一次|实际运行时).{0,90}"
    r"(?:报错|失败|写错|答错|写反|漏写|不生效|结果不对).{0,90}"
    r"(?:改成|改为|改用|修正|重新验证)"
)
_EXPECTED = re.compile(
    r"^(?:(?:如果|若|假设|试试|选做|自测|预期|预计|应该|应当)|"
    r"(?:.*?)(?:预期|预计|按预期|应当|应该)\s*(?:会)?\s*(?:报错?|被拒|拒绝))"
)
_PLACEHOLDER = re.compile(r"^(?:TODO\b|待[补写填]|待完成|未填写|略$)", re.IGNORECASE)
_LIMIT = 6
_MAX_EXCERPT = 260


def _git(repo_root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo_root), "--no-pager", "-c", "core.quotepath=false",
         "-c", "color.ui=false", "-c", "log.showSignature=false", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        check=True, timeout=25,
    ).stdout


def _label_kind(label: str) -> str:
    return "observations" if label in {"观察", "自述", "复盘"} else "pitfalls"


def _marker(text: str) -> tuple[str, str] | None:
    plain = text.replace("**", "").strip()
    match = _NOTE.fullmatch(plain)
    if match:
        return _label_kind(match["label"]), match["body"]
    if _HEADING.fullmatch(plain):
        return _label_kind(plain), ""
    if text.startswith("**自述"):
        if "✅" in plain and ("这次答对" in plain or "本次答对" in plain):
            return "observations", ""
        if _BAD_REVIEW.search(plain):
            return "pitfalls", plain
        if "✅" in plain:
            return "observations", ""
    return None


def _segments(lines: list[tuple[bool, str]], path: str):
    kind = None
    excerpt: list[str] = []
    in_code = False
    comment_only = False

    def flush():
        nonlocal kind, excerpt
        text = " ".join(excerpt)[:_MAX_EXCERPT]
        detected = kind
        if kind == "observations" and not _EXPECTED.search(text) and _RECORDED_ERROR.search(text):
            detected = "pitfalls"
        result = (detected, text) if detected and text else None
        kind, excerpt = None, []
        return result

    suffix = PurePosixPath(path).suffix.lower()
    for added, original in lines:
        line = original.strip()
        is_comment = bool(re.match(r"^(?:--|#)(?:\s|$)", line) or line.startswith("--"))
        if line.startswith(("\x60" * 3, "~~~")):
            in_code = not in_code
            continue
        if in_code:
            continue
        # Markdown 单独标题、粗体说明，或练习文件里的注释/文档字符串标签。
        plain = re.sub(r"^(?:--|#{1,6}|[-*])\s+", "", line).strip()
        marker = _marker(plain) if (suffix != ".sql" or is_comment) else None
        if marker:
            item = flush()
            if item:
                yield item
            kind, line = marker
            comment_only = suffix in {".sql", ".py"} and is_comment
            if not line or not added:
                continue
            if kind == "pitfalls" and _EXPECTED.search(line):
                kind = None
                continue
        elif (plain.startswith(("状态：", "补充：", "原因：")) or
              line.startswith(("##", "**", "-- 【", "-- 选做", '"""', "'''")) or
              (comment_only and line and not is_comment) or
              (kind == "observations" and not line and excerpt)):
            item = flush()
            if item:
                yield item
            continue
        elif not added or not kind or not line:
            continue
        else:
            line = plain
        if line.endswith(("？", "?")):
            # 去掉跨行观察题的题干，避免把它当成用户的答案。
            if kind == "observations" and len(excerpt) == 1:
                excerpt.clear()
            continue
        if (_PLACEHOLDER.match(line) or len(line) < 4 or
            (kind == "pitfalls" and _EXPECTED.search(line))):
            continue
        if sum(map(len, excerpt)) < _MAX_EXCERPT:
            excerpt.append(" ".join(line.split())[:_MAX_EXCERPT])
    item = flush()
    if item:
        yield item


def _patch_hunks(patch: str):
    path = ""
    hunk: list[tuple[bool, str]] | None = None
    for line in patch.split("\n"):
        if line.startswith(("diff --git ", "@@", "\x1e")):
            if path and hunk:
                yield path, hunk
            hunk = [] if line.startswith("@@ ") else None
            if line.startswith(("diff --git ", "\x1e")):
                path = ""
        elif hunk is None and line.startswith("+++ b/"):
            # -c core.quotepath=false 保留常见 UTF-8 路径；含控制字符的路径不采样。
            candidate = line.removeprefix("+++ b/").rstrip("\t\r")
            path = candidate if _ALLOWED.fullmatch(candidate) else ""
        elif hunk is not None and line.startswith(("+", " ")):
            hunk.append((line.startswith("+"), line[1:]))
    if path and hunk:
        yield path, hunk


def read_weekly_evidence(
    repo_root: Path, since: datetime, until: datetime, *, revision: str = "HEAD",
) -> dict:
    """只读 (since, until] 内的已提交新增文字；区分普通观察和确有记录的错误。"""
    output: dict = {"observations": [], "pitfalls": []}
    if since.utcoffset() is None or until.utcoffset() is None or since >= until:
        raise ValueError("需要有效的带时区周报时间范围")
    try:
        snapshot = _git(repo_root, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip()
        first, last = int(since.timestamp()), int(until.timestamp())
        patch = _git(
            repo_root, "log", "--format=%x1e%ct", "--no-merges", "--max-count=80",
            f"--since-as-filter=@{first + 1}", f"--until=@{last}", "--find-renames",
            "--diff-filter=AMR", "--no-ext-diff", "--no-textconv", "--src-prefix=a/",
            "--dst-prefix=b/", "--unified=3", "-p", snapshot, "--", *_SCOPE,
        )
    except (OSError, subprocess.SubprocessError):
        return {**output, "error": "无法读取已提交的周内学习改动"}

    seen: set[tuple[str, str, str]] = set()
    for path, hunk in _patch_hunks(patch):
        for kind, text in _segments(hunk, path):
            key = kind, path, text
            if key not in seen and len(output[kind]) < _LIMIT:
                output[kind].append({"file": path, "text": text})
                seen.add(key)
        if all(len(items) >= _LIMIT for items in output.values()):
            break
    return output
