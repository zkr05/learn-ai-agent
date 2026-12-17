"""读取仓库外的学习笔记，为每段保留原文和来源。"""

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from note_classification import NoteAnalysis


class NoteRecord(TypedDict):
    id: int
    file: str
    line: int
    text: str


def check_note_format(file: str) -> None:
    if Path(file).suffix.lower() not in {".txt", ".md"}:
        raise ValueError(f"仅支持 .txt 和 .md 笔记：{file}")


def load_notes(paths: list[Path]) -> list[NoteRecord]:
    """按传入文件的顺序读取 UTF-8 笔记。"""
    documents = []
    for path in paths:
        check_note_format(str(path))
        documents.append((str(path), path.read_text(encoding="utf-8")))
    return split_note_contents(documents)


def split_note_contents(documents: list[tuple[str, str]]) -> list[NoteRecord]:
    """把文件名与正文拆成有编号、可定位行号的段落。"""
    records: list[NoteRecord] = []
    for file, content in documents:
        text = content.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        lines = text.split("\n")
        paragraph: list[str] = []
        start_line = 1
        # 补一个空行，使末尾没有空行的段落也走同一个保存逻辑。
        for line_number, line in enumerate(lines + [""], start=1):
            if line.strip():
                if not paragraph:
                    start_line = line_number
                paragraph.append(line)
            elif paragraph:
                records.append({
                    "id": len(records) + 1,
                    "file": file,
                    "line": start_line,
                    "text": "\n".join(paragraph),
                })
                paragraph.clear()
    return records


def classify_locally(notes: list[NoteRecord], *, model: str = "") -> "NoteAnalysis":
    from note_classification import NoteAnalysis, classify_notes

    def ask_model(system: str, user: str) -> str:
        repo_root = str(Path(__file__).resolve().parent.parent)
        if repo_root not in sys.path:
            sys.path.insert(0, repo_root)
        from agent_kit import call_llm, resolve_backend
        import httpx
        from openai import OpenAI, OpenAIError

        config = resolve_backend("local")
        if model:
            config["model"] = model
        try:
            # 和测试连接保持一致，避免环境代理或重定向把本地笔记发给其他服务。
            with httpx.Client(trust_env=False, follow_redirects=False) as transport, OpenAI(
                base_url=config["base_url"], api_key=config["api_key"],
                timeout=90.0, max_retries=0, http_client=transport,
            ) as client:
                text, _ = call_llm(
                    client, config, system, user, [],
                    temperature=0,
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": "note_analysis", "schema": NoteAnalysis.model_json_schema()},
                    },
                )
        except OpenAIError as error:
            raise ValueError(f"本地模型调用失败（{type(error).__name__}）") from error
        return text or ""

    return classify_notes(notes, ask_model)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="读取学习笔记，输出 JSON 记录、事件分类或 Markdown 复盘。")
    parser.add_argument("files", nargs="+", type=Path, help="UTF-8 编码的 .txt 或 .md 文件")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--classify", action="store_true", help="使用本地模型判断笔记里的事件状态")
    mode.add_argument("--report", action="store_true", help="核对出处并输出 Markdown 复盘")
    args = parser.parse_args()
    try:
        notes = load_notes(args.files)
        if args.report:
            from note_report import render_notes_report

            print(render_notes_report(notes, classify_locally(notes)))
        else:
            output = classify_locally(notes).model_dump() if args.classify else notes
            print(json.dumps(output, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))
