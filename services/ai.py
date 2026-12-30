"""DeepSeek API 接入：为笔记生成摘要与标签。

约定：
- 任何异常（超时 / API 报错 / JSON 解析失败）都不向上抛，而是返回空结构并打日志。
- API Key 只从环境变量读取，代码里不出现硬编码密钥。
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
MAX_INPUT_CHARS = int(os.getenv("AI_MAX_INPUT_CHARS", "6000"))
MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "512"))
TIMEOUT = float(os.getenv("AI_TIMEOUT", "30"))

MAX_SUMMARY_CHARS = 300
MAX_TAGS = 6

EMPTY_RESULT: Dict[str, Any] = {"summary": "", "tags": []}

SYSTEM_PROMPT = """你是一个中文笔记整理助手。请阅读用户提供的 Markdown 笔记，输出**严格 JSON**（不要 markdown 代码块、不要任何解释文字），格式如下：
{"summary": "150 字以内的中文核心摘要", "tags": ["标签1", "标签2"]}

要求：
1. summary 只写笔记本身的事实，不要出现「这篇笔记讲述了」之类的套话，不超过 150 字。
2. tags 取 3 到 6 个，每个标签不超过 12 个字，优先使用专有名词/技术名，不要带 # 号，不要重复。
3. 只输出 JSON 对象本身。"""

USER_PROMPT_TEMPLATE = """请为下面的笔记生成摘要和标签，只返回 JSON：

---
{content}
---"""

_FENCE_RE = re.compile(r"^\s*```(?:json|JSON)?\s*|\s*```\s*$")


def _strip_code_fence(text: str) -> str:
    """去掉模型偶尔包裹的 ```json ... ``` 代码块。"""
    return _FENCE_RE.sub("", text.strip()).strip()


def _parse_json(text: str) -> Dict[str, Any]:
    """从模型返回文本中解析出 JSON 对象，解析失败抛 ValueError。"""
    raw = _strip_code_fence(text)
    if not raw:
        raise ValueError("模型返回为空")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # 兜底：截取第一个 { 到最后一个 } 之间的内容再试一次
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"未找到 JSON 片段：{raw[:120]!r}") from None
        try:
            return json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON 解析失败：{exc}") from None


def _clean_tags(value: Any) -> List[str]:
    """把标签规整成去重、去 # 号、去逗号的字符串列表。"""
    if isinstance(value, str):
        candidates = re.split(r"[,，、;；\n]+", value)
    elif isinstance(value, (list, tuple)):
        candidates = [str(item) for item in value]
    else:
        candidates = []

    tags: List[str] = []
    seen = set()
    for item in candidates:
        tag = str(item).strip().lstrip("#").strip().strip(",，、")
        if not tag or len(tag) > 20:
            continue
        key = tag.lower()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag)
        if len(tags) >= MAX_TAGS:
            break
    return tags


def _normalize(data: Dict[str, Any]) -> Dict[str, Any]:
    """把模型 JSON 规整为固定结构，字段缺失或类型不符时降级为空。"""
    if not isinstance(data, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    summary = data.get("summary") or ""
    if not isinstance(summary, str):
        summary = str(summary)
    summary = " ".join(summary.split())[:MAX_SUMMARY_CHARS]
    return {"summary": summary, "tags": _clean_tags(data.get("tags"))}


def generate_summary(content: str) -> Dict[str, Any]:
    """调用 DeepSeek 生成摘要与标签。

    返回 {"summary": str, "tags": [str, ...]}；失败时返回空结构，绝不抛异常。
    """
    text = (content or "").strip()
    if not text:
        return {"summary": "", "tags": []}

    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        logger.warning("DEEPSEEK_API_KEY 未配置，跳过 AI 摘要生成")
        return {"summary": "", "tags": []}

    try:
        # 延迟导入：即使没装 openai 包，主流程（CRUD）也能正常跑
        from openai import OpenAI

        client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL, timeout=TIMEOUT)
        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": USER_PROMPT_TEMPLATE.format(content=text[:MAX_INPUT_CHARS]),
                },
            ],
            temperature=0.2,
            max_tokens=MAX_TOKENS,
            response_format={"type": "json_object"},
        )
        raw = (response.choices[0].message.content or "") if response.choices else ""
        result = _normalize(_parse_json(raw))
        logger.info("AI 摘要生成成功：%d 个标签", len(result["tags"]))
        return result
    except Exception as exc:  # noqa: BLE001 - 这里是业务降级点，任何异常都不该冒泡
        logger.warning("AI 摘要生成失败，已降级为空摘要：%s: %s", type(exc).__name__, exc)
        return {"summary": "", "tags": []}


def run_summary_job(note_id: int) -> None:
    """BackgroundTasks 入口：为指定笔记生成摘要与标签并写回数据库。

    使用独立会话（不依赖请求生命周期），失败时保留原有 summary/tags 不动。
    """
    # 延迟导入，避免与 models/database 形成导入期循环
    from database import SessionLocal
    from models import Note

    db = SessionLocal()
    try:
        note = db.get(Note, note_id)
        if note is None:
            logger.warning("AI 任务跳过：笔记 %s 不存在（可能已被删除）", note_id)
            return

        result = generate_summary(note.content)
        if not result["summary"] and not result["tags"]:
            logger.info("笔记 %s 未获得 AI 结果，保持原有 summary/tags 不变", note_id)
            return

        if result["summary"]:
            note.summary = result["summary"]
        if result["tags"]:
            note.tags = ",".join(result["tags"])
        db.commit()
        logger.info("笔记 %s 已写入 AI 摘要与 %d 个标签", note_id, len(result["tags"]))
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.exception("写入 AI 摘要失败（笔记 %s）：%s", note_id, exc)
    finally:
        db.close()
