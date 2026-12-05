"""黑名单表。

大白话：谁被拉黑了、为什么、什么时候、谁操作的、解除了没有。

为什么解除不用删行，而是把 is_active 改成 False？
    因为「这个人 3 月被拉黑过、5 月解除了」这件事本身是有价值的记录。
    删了行就查不到历史，以后出争议说不清楚。
    所以这里的套路和第 8 步的「产品下架」一样：标记，不删除。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class BlacklistEntry(Base):
    __tablename__ = "blacklist"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 被拉黑的用户
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # 拉黑原因，比如「模拟逾期未还」
    reason: Mapped[str] = mapped_column(String(255), nullable=False)

    # 这条记录是否还生效。True = 目前还在黑名单里
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )

    # 谁拉的（管理员用户 id）
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    # 谁解除的、什么时候解除的
    removed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def __repr__(self) -> str:
        state = "生效中" if self.is_active else "已解除"
        return f"<BlacklistEntry user_id={self.user_id} {state}>"
