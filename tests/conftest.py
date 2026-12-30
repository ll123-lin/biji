"""pytest 公共夹具。

注意：环境变量必须在 import main 之前设置好，因为 database.py / services/ai.py
在导入时就会读取环境变量。
"""

from __future__ import annotations

import os
import pathlib
import tempfile

import pytest

_TMP_DIR = pathlib.Path(tempfile.mkdtemp(prefix="kb-test-"))

# 用临时库，避免污染 data/kb.db
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test_kb.db').as_posix()}"
# 测试中不真的调用 DeepSeek
os.environ["DEEPSEEK_API_KEY"] = ""
# 测试中关闭鉴权
os.environ["KB_USERNAME"] = "admin"
os.environ["KB_PASSWORD"] = ""


@pytest.fixture(scope="session")
def client():
    """整个测试会话共用一个 TestClient（进入上下文以触发 lifespan 建表）。"""
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _clean_db():
    """每个用例开始前清空 notes 表。"""
    from sqlalchemy import delete

    from database import SessionLocal
    from models import Note

    db = SessionLocal()
    try:
        db.execute(delete(Note))
        db.commit()
    finally:
        db.close()
    yield
