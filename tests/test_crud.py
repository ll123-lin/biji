"""M1/M2/M3 冒烟测试：CRUD、搜索、标签筛选、AI 降级。"""

from __future__ import annotations


def _create(client, title: str = "测试笔记", content: str = "# 你好\n\n正文内容") -> int:
    resp = client.post(
        "/save",
        data={"title": title, "content": content},
        follow_redirects=False,
    )
    assert resp.status_code == 303, resp.text
    return int(resp.headers["location"].rsplit("/", 1)[-1])


def test_index_empty(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "还没有笔记" in resp.text


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_create_and_detail(client):
    note_id = _create(client, "我的第一篇笔记", "**加粗** 内容")

    resp = client.get(f"/note/{note_id}")
    assert resp.status_code == 200
    assert "我的第一篇笔记" in resp.text
    # 正文通过 data-raw 传给前端 marked 渲染
    assert "data-raw=" in resp.text

    # 列表页应出现该笔记
    assert "我的第一篇笔记" in client.get("/").text


def test_update(client):
    note_id = _create(client, "旧标题", "旧内容")

    resp = client.post(
        f"/update/{note_id}",
        data={"title": "新标题", "content": "新内容"},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    detail = client.get(f"/note/{note_id}")
    assert "新标题" in detail.text
    assert "新内容" in detail.text


def test_delete(client):
    note_id = _create(client, "待删除", "内容")

    resp = client.post(f"/delete/{note_id}", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"

    assert client.get(f"/note/{note_id}").status_code == 404
    assert "待删除" not in client.get("/").text


def test_404(client):
    assert client.get("/note/999999").status_code == 404
    assert client.get("/edit/999999").status_code == 404
    assert client.post("/delete/999999", follow_redirects=False).status_code == 404


def test_edit_page(client):
    note_id = _create(client, "可编辑", "原始正文")
    resp = client.get(f"/edit/{note_id}")
    assert resp.status_code == 200
    assert f"/update/{note_id}" in resp.text
    assert "原始正文" in resp.text


def test_search(client):
    _create(client, "FastAPI 入门", "用 uvicorn 启动")
    _create(client, "Docker 笔记", "compose 编排")

    hit = client.get("/", params={"q": "FastAPI"})
    assert hit.status_code == 200
    assert "FastAPI 入门" in hit.text
    assert "Docker 笔记" not in hit.text

    # 搜索正文
    body_hit = client.get("/", params={"q": "compose"})
    assert "Docker 笔记" in body_hit.text

    # 无结果
    miss = client.get("/", params={"q": "完全不存在的关键词"})
    assert "没有匹配的笔记" in miss.text


def test_tag_filter(client):
    """标签筛选必须精确命中单个标签，不能被前缀包含误伤。"""
    from database import SessionLocal
    from models import Note

    db = SessionLocal()
    try:
        db.add(Note(title="数据库笔记", content="x", tags="SQL,运维"))
        db.add(Note(title="嵌入式笔记", content="y", tags="SQLite"))
        db.commit()
    finally:
        db.close()

    resp = client.get("/", params={"tag": "SQL"})
    assert resp.status_code == 200
    assert "数据库笔记" in resp.text
    # tags 里 SQLite 不应被 "SQL" 误命中
    assert "嵌入式笔记" not in resp.text


def test_ai_disabled_degrades_gracefully(client):
    """DEEPSEEK_API_KEY 为空时保存笔记仍应成功，只是 summary/tags 为空。"""
    note_id = _create(client, "无 Key 场景", "正文")
    resp = client.get(f"/note/{note_id}")
    assert resp.status_code == 200
    assert "尚无摘要" in resp.text


def test_ai_parse_fallbacks():
    """services/ai.py 的 JSON 解析与规整逻辑（不联网）。"""
    from services import ai

    assert ai._parse_json('```json\n{"summary": "s", "tags": ["a"]}\n```')["summary"] == "s"
    assert ai._parse_json('前言 {"summary": "s", "tags": []} 后记')["summary"] == "s"

    normalized = ai._normalize({"summary": " 多  空白 ", "tags": ["#FastAPI", "fastapi", "SQLite"]})
    assert normalized["summary"] == "多 空白"
    assert normalized["tags"] == ["FastAPI", "SQLite"]  # 去 # 号 + 大小写去重

    assert ai._normalize({"summary": None, "tags": "a,b,c"})["tags"] == ["a", "b", "c"]
    assert ai._normalize({})["tags"] == []


def test_ai_parse_invalid_returns_empty():
    """非法 JSON 不应抛异常，generate_summary 应返回空结构。"""
    from services import ai

    assert ai.generate_summary("") == {"summary": "", "tags": []}
