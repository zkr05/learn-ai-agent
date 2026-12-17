# -*- coding: utf-8 -*-
"""study-review agent 的 HTTP 服务层：把复盘能力包成可调用的接口。

启动方式（在 study-review-agent 目录下执行）：
    uvicorn api_server:app --reload --port 8000

自动生成的接口文档（浏览器打开）：
    http://127.0.0.1:8000/docs
"""

import logging
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from contextlib import asynccontextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from datetime import datetime
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, field_validator
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from reports_store import (available_weeks, normalize_week, read_report_text,
                           list_reports as store_list_reports, backend_name)
from note_report import NotesReport, build_notes_report
from cloud_endpoint import INVALID_ADDRESS
from note_models import (NoteConnection, check_connection_input, classify_cloud,
                         default_local_model, list_models)
from profile_api import resolve_connection, router as profile_router
from profile_store import ProfileError, ProfileRef
from review_agent import run_once
from review_notes import check_note_format, classify_locally, split_note_contents
from task_store import TaskStore

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 一个任务库只对应一个 API 进程；启动时把上次中断的任务归为失败。
    store = TaskStore.from_env()
    store.initialize()
    app.state.task_store = store
    yield


app = FastAPI(title="study-review agent API", version="0.1", lifespan=lifespan)
app.include_router(profile_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ReportRequest(BaseModel):
    """触发一次复盘的请求体。"""

    backend: Literal["local", "cloud", "auto"] = Field(
        "auto",
        description="模型后端：local 用本机 Ollama，cloud 用云端 API，auto 自动探测",
    )

    days: int = Field(
        7, ge=1, le=90,
        description="复盘最近多少天的数据（1~90）",
    )


class NoteInput(BaseModel):
    name: str = Field(examples=["学习笔记.txt"])
    text: str = Field(examples=["今天读了 JOIN 的例题，并手算了结果。"])

    @field_validator("name")
    @classmethod
    def validate_note_name(cls, name: str) -> str:
        if not name.strip() or "/" in name or "\\" in name:
            raise ValueError("请传文件名，例如 学习笔记.txt")
        check_note_format(name)
        return name


class NotesReviewRequest(BaseModel):
    notes: list[NoteInput] = Field(min_length=1)
    connection: NoteConnection | ProfileRef = Field(default_factory=lambda: NoteConnection(mode="local"))


class NotesReviewResponse(BaseModel):
    paragraph_count: int
    markdown: str
    report: NotesReport


class ReportSummary(BaseModel):
    """单份周报的目录信息（/reports 列表里的一项）。"""

    week: str
    file: str
    size_bytes: int
    modified: str


class ReportList(BaseModel):
    """GET /reports 的响应体：外面套一层对象，以后加 total/cursor 不破坏兼容。"""

    reports: list[ReportSummary]


def mount_workspace(application: FastAPI, dist: Path) -> None:
    """在启动时选择首页。只安装 Python 的环境仍然可以使用原版网页。"""
    legacy = HERE / "web" / "index.html"
    index = dist / "index.html"
    assets = dist / "assets"
    if index.is_file() and assets.is_dir():
        application.mount("/assets", StaticFiles(directory=assets), name="assets")
    else:
        index = legacy

    @application.get("/", include_in_schema=False)
    def review_workspace() -> FileResponse:
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})

    @application.get("/legacy", include_in_schema=False)
    def legacy_workspace() -> FileResponse:
        return FileResponse(legacy, media_type="text/html")


mount_workspace(app, HERE / "frontend" / "dist")


@app.get("/health")
def health() -> dict:
    """健康检查：服务活着就返回 ok，并报出当前用的是哪个存储后端。

    把 store 报出来是为了能一眼确认 STUDY_STORE 生效了 —— 否则切完后端
    服务照样能起，你分不清到底是切成功了还是根本没读环境变量。
    """
    return {"status": "ok", "store": backend_name()}


# ---------------------------------------------------------------- 后台任务
def _run_report_task(store: TaskStore, task_id: str, backend: str, days: int) -> None:
    """跑一次复盘，保存终态。模型调用期间不持有 SQLite 写事务。

    注意：这是**同步函数**（def）。run_once 里全是阻塞调用（OpenAI 同步客户端 + git 子进程），
         所以要让 FastAPI 把它丢进线程池。写成 async def 会堵死整个事件循环。
    """
    if not store.start(task_id):
        return
    try:
        result = run_once(backend=backend, days=days)
    except Exception as exc:
        # 原始异常可能带有模型服务的请求信息，不把它写进持久库或接口。
        error = f"{type(exc).__name__}: 复盘任务失败。"
        logger.error("复盘任务 %s 失败 (%s)", task_id, type(exc).__name__)
        store.fail(task_id, error)
    else:
        store.complete(task_id, result)


@app.post("/report", status_code=202)
def create_report(req: ReportRequest, background: BackgroundTasks, request: Request) -> dict:
    """登记一次复盘任务，**立刻**返回 202；进度用 GET /tasks/{task_id} 查。

    为什么是 202：HTTP 语义 =「请求我收到了，但还没做完」。
    和 200 的区别 —— 200 意味着内容已经躺在响应体里了。
    """
    store: TaskStore = request.app.state.task_store
    task_id = store.create(req.backend, req.days)
    background.add_task(_run_report_task, store, task_id, req.backend, req.days)
    return {"task_id": task_id, "status": "pending", "poll": f"/tasks/{task_id}"}


@app.exception_handler(ProfileError)
async def profile_error(request: Request, error: ProfileError):
    return JSONResponse(status_code=error.status, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # FastAPI 默认会把不合法的输入回显给客户端，连接配置和笔记不应出现在错误里。
    if request.url.path.startswith("/notes/"):
        if any("base_url" in item["loc"] and item["type"] == "value_error" for item in error.errors()):
            return JSONResponse(status_code=422, content={"detail": INVALID_ADDRESS})
        if request.url.path.startswith("/notes/profiles"):
            return JSONResponse(status_code=422, content={"detail": "请检查配置名称、模型和接口地址。"})
        return JSONResponse(status_code=422, content={"detail": "请检查模型配置、笔记正文和文件格式（.txt 或 .md）。"})
    return await request_validation_exception_handler(request, error)


@app.get("/notes/models/config")
def note_model_config() -> dict:
    return {"local_model": default_local_model()}


@app.post("/notes/models/test")
def test_model_connection(connection: NoteConnection | ProfileRef, request: Request) -> dict:
    """读取可用模型列表。测试请求只带连接配置，无需笔记。"""
    settings, authorization = resolve_connection(request, connection)
    try:
        models = list_models(settings, authorization)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"models": models}


@app.post("/notes/review", response_model=NotesReviewResponse)
def review_note_contents(req: NotesReviewRequest, request: Request) -> NotesReviewResponse:
    """根据请求中提供的笔记正文生成 Markdown 复盘。"""
    records = split_note_contents([(note.name, note.text) for note in req.notes])
    if not records:
        raise HTTPException(status_code=422, detail="请提供至少一段学习笔记。")
    connection, authorization = resolve_connection(request, req.connection)
    try:
        check_connection_input(connection, authorization)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        if connection.mode == "cloud":
            analysis = classify_cloud(records, connection, authorization)
        else:
            analysis = classify_locally(records, model=connection.model)
    except ValueError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    report = build_notes_report(records, analysis)
    return NotesReviewResponse(
        paragraph_count=len(records),
        markdown=report.to_markdown(),
        report=report,
    )


@app.get("/tasks/{task_id}")
def read_task(task_id: str, request: Request) -> dict:
    """查询后台任务的状态和结果。"""
    store: TaskStore = request.app.state.task_store
    task = store.read(task_id)
    if task is None:
        raise HTTPException(
            status_code=404,
            detail=f"没有 {task_id} 这个任务",
        )
    return task


@app.get("/reports", response_model=ReportList)
def list_reports() -> dict:
    """列出所有周报的目录信息（周次、文件名、大小、修改日期），不返回正文。

    只想看某一周的正文，用 GET /reports/{week}。
    """
    reports = []
    for m in store_list_reports():
        reports.append({
            "week": m.week,
            "file": f"{m.week}-review.md",
            "size_bytes": m.size_bytes,
            # 契约里 modified 是 ISO(UTC)；展示要转回本地时区，否则凌晨写的报告会差一天
            "modified": datetime.fromisoformat(m.modified).astimezone().strftime("%Y-%m-%d"),
        })
    return {"reports": reports}


@app.get("/reports/{week}")
def read_report(week: str) -> dict:
    """读取指定周次的周报正文。

    Args:
        week: 周次，形如 2026-W39（也接受 W39 / 2026-w39 等写法）。
    """
    w = normalize_week(week)
    if w is None:
        # 400：参数本身不合法 —— 客户端该改格式
        raise HTTPException(
            status_code=400,
            detail=f"无法识别的周次：{week}。请用 2026-W39 这样的格式。",
        )

    content = read_report_text(w)
    if content is None:
        # 404：参数合法，但服务器上确实没有这个资源
        raise HTTPException(
            status_code=404,
            detail=f"没有 {w} 的周报。可选周次: {available_weeks()}",
        )

    return {"week": w, "content": content}

