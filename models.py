"""SQLAlchemy ORM 模型。"""

from __future__ import annotations

from datetime import datetime
from typing import List

from sqlalchemy import DateTime, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def _now() -> datetime:
    """本地时间（容器内通过 TZ 环境变量指定时区），比 SQLite 的 UTC CURRENT_TIMESTAMP 更直观。"""
    return datetime.now()


class Note(Base):
    """笔记表。

    tags 以英文逗号分隔的字符串存储，避免为一对多关系引入额外的表。
    """

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now, server_default=func.now(), nullable=False
    )

    @property
    def tag_list(self) -> List[str]:
        """把逗号分隔的 tags 拆成列表，供模板使用。"""
        if not self.tags:
            return []
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Note id={self.id} title={self.title!r}>"
