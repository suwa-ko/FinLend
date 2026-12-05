"""站内消息表。

大白话：平台给用户发的「小纸条」。比如：
    - 系统通知：「你已被列入黑名单，原因是……」
    - 审批结果：「你的借款申请已通过，等待签约」
    - 还款提醒：「你的第 3 期还款还有 2 天到期」

注意 type 这个字段：它是用来给前端分组的（不同图标、不同颜色）。
取值约定见 app/services/message.py 里的常量。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 收件人。index=True 是因为「查我的消息」是最频繁的操作
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # 消息类型：system（系统）/ approval（审批）/ repayment（还款）
    type: Mapped[str] = mapped_column(String(20), nullable=False, default="system")

    title: Mapped[str] = mapped_column(String(100), nullable=False)

    # 正文用 Text 而不是 String：String 有长度上限，Text 可以放长文
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # 已读状态。默认未读
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )

    # 什么时候读的（未读时为空）
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        state = "已读" if self.is_read else "未读"
        return f"<Message id={self.id} user_id={self.user_id} {state} {self.title!r}>"
