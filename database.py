"""数据库连接与会话管理。

连接串来自环境变量 DATABASE_URL，默认使用相对路径的 SQLite 文件。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# 在读取任何环境变量之前加载 .env（文件不存在则静默跳过）。
# 必须放在其它本地模块被 import 之前，因为 ai.py 也在导入时读取环境变量。
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - python-dotenv 未安装时降级为仅读取真实环境变量
    pass

DEFAULT_DATABASE_URL = "sqlite:///./data/kb.db"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL).strip() or DEFAULT_DATABASE_URL


def _ensure_sqlite_dir(url: str) -> None:
    """SQLite 用相对路径时，先建好 data/ 目录，避免首次启动报 unable to open database file。"""
    if not url.startswith("sqlite"):
        return
    _, sep, tail = url.partition(":///")
    if not sep or not tail or tail == ":memory:":
        return
    db_path = Path(tail.split("?", 1)[0])
    if db_path.parent and str(db_path.parent) not in ("", "."):
        db_path.parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_dir(DATABASE_URL)

# SQLite 在多线程（BackgroundTasks 线程池）中共享连接，必须关闭 same_thread 校验
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


def get_db() -> Iterator[Session]:
    """FastAPI 依赖注入用的数据库会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
