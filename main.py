"""Personal-KB：个人知识库与 AI 自动归纳系统 —— FastAPI 入口。

路由一览：
    GET  /                 列表 + 搜索 + 标签筛选
    GET  /new              新建页
    POST /save             保存新笔记（触发后台 AI 摘要）
    GET  /note/{id}        详情页
    GET  /edit/{id}        编辑页
    POST /update/{id}      更新笔记（触发后台 AI 摘要）
    POST /delete/{id}      删除笔记
    GET  /healthz          健康检查（容器 HEALTHCHECK 用）
"""

from __future__ import annotations

import base64
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import Note
from services import ai

BASE_DIR = Path(__file__).resolve().parent

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("kb")

# --- 单用户鉴权配置（KB_PASSWORD 留空 = 关闭应用层鉴权）---
KB_USERNAME = os.getenv("KB_USERNAME", "admin")
KB_PASSWORD = os.getenv("KB_PASSWORD", "")

# 不需要鉴权的路径前缀
PUBLIC_PATH_PREFIXES = ("/static/", "/healthz", "/favicon.ico")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动时建表（幂等）。"""
    Base.metadata.create_all(bind=engine)
    logger.info("数据库已就绪：%s", engine.url)
    logger.info("应用层鉴权：%s", "已开启" if KB_PASSWORD else "未开启（请确保 Nginx 层已保护）")
    yield


app = FastAPI(
    title="Personal-KB",
    description="个人知识库与 AI 自动归纳系统",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


# --------------------------------------------------------------------------- #
# 鉴权：HTTP Basic Auth（单用户）
# --------------------------------------------------------------------------- #
def _basic_auth_ok(request: Request) -> bool:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
    except Exception:  # noqa: BLE001
        return False
    username, _, password = decoded.partition(":")
    return secrets.compare_digest(username, KB_USERNAME) and secrets.compare_digest(
        password, KB_PASSWORD
    )


@app.middleware("http")
async def basic_auth_middleware(request: Request, call_next):
    if not KB_PASSWORD or request.url.path.startswith(PUBLIC_PATH_PREFIXES):
        return await call_next(request)
    if not _basic_auth_ok(request):
        return Response(
            status_code=401,
            content="需要登录",
            headers={"WWW-Authenticate": 'Basic realm="Personal-KB"'},
        )
    return await call_next(request)


# --------------------------------------------------------------------------- #
# 内部辅助
# --------------------------------------------------------------------------- #
def _get_note_or_404(db: Session, note_id: int) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"笔记 {note_id} 不存在")
    return note


def _collect_all_tags(db: Session) -> List[str]:
    """汇总全库标签，供列表页做筛选 chips。"""
    tags = set()
    for raw in db.scalars(select(Note.tags)).all():
        if not raw:
            continue
        for tag in raw.split(","):
            tag = tag.strip()
            if tag:
                tags.add(tag)
    return sorted(tags)


def _render(request: Request, name: str, context: dict) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name=name, context=context)


# --------------------------------------------------------------------------- #
# 页面路由
# --------------------------------------------------------------------------- #
@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    q: str = "",
    tag: str = "",
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """列表页：按更新时间倒序，支持关键词搜索 + 标签筛选。"""
    keyword = q.strip()
    active_tag = tag.strip()

    stmt = select(Note)

    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.where(
            or_(
                Note.title.like(like),
                Note.content.like(like),
                Note.summary.like(like),
                Note.tags.like(like),
            )
        )

    if active_tag:
        # tags 以 ",a,b," 的形式做首尾补齐后精确匹配单个标签，避免 "SQL" 命中 "SQLite"
        wrapped = literal(",") + func.coalesce(Note.tags, literal("")) + literal(",")
        stmt = stmt.where(wrapped.like(f"%,{active_tag},%"))

    stmt = stmt.order_by(Note.updated_at.desc(), Note.id.desc())
    notes = db.scalars(stmt).all()

    return _render(
        request,
        "index.html",
        {
            "notes": notes,
            "q": keyword,
            "tag": active_tag,
            "all_tags": _collect_all_tags(db),
            "total": len(notes),
        },
    )


@app.get("/new", response_class=HTMLResponse)
def new_note_page(request: Request) -> HTMLResponse:
    return _render(request, "edit.html", {"note": None, "action": "/save", "heading": "新建笔记"})


@app.post("/save")
def save_note(
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    content: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """保存新笔记，并异步触发 AI 摘要任务。"""
    note = Note(title=title.strip() or "未命名笔记", content=content)
    db.add(note)
    db.commit()
    db.refresh(note)

    logger.info("已创建笔记 %s", note.id)
    background_tasks.add_task(ai.run_summary_job, note.id)

    return RedirectResponse(url=f"/note/{note.id}", status_code=303)


@app.get("/note/{note_id}", response_class=HTMLResponse)
def note_detail(note_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    note = _get_note_or_404(db, note_id)
    return _render(request, "detail.html", {"note": note})


@app.get("/edit/{note_id}", response_class=HTMLResponse)
def edit_note_page(note_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    note = _get_note_or_404(db, note_id)
    return _render(
        request,
        "edit.html",
        {"note": note, "action": f"/update/{note.id}", "heading": "编辑笔记"},
    )


@app.post("/update/{note_id}")
def update_note(
    note_id: int,
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    content: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """更新笔记，并异步重新生成摘要/标签。"""
    note = _get_note_or_404(db, note_id)
    note.title = title.strip() or note.title
    note.content = content
    db.commit()

    logger.info("已更新笔记 %s", note.id)
    background_tasks.add_task(ai.run_summary_job, note.id)

    return RedirectResponse(url=f"/note/{note.id}", status_code=303)


@app.post("/delete/{note_id}")
def delete_note(note_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    note = _get_note_or_404(db, note_id)
    db.delete(note)
    db.commit()
    logger.info("已删除笔记 %s", note_id)
    return RedirectResponse(url="/", status_code=303)
