"""续期令牌（refresh token）的记账表。

大白话：为什么需要这张表？
    JWT 令牌一旦发出去就改不了了，没法在上面写「这张票已作废」。
    用户点「退出登录」时，我们希望那张 7 天有效的长票立刻失效，
    所以得在数据库里记一笔：这张票（用 jti 这个唯一编号标识）作废了。
    以后来续期时，先查这张表——已作废就拒绝。

jti 是什么：JWT 里的一个标准字段（JWT ID），就是这张票的唯一编号，
    相当于票据上的流水号。有了它，我们才能精确地作废某一张票。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 这张票属于谁。index=True 是因为以后可能按用户查「他登录了哪些设备」
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # 票的唯一编号，登录时随机生成一个 32 位的十六进制字符串
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)

    # 这张票什么时候过期（留档用。真正的过期判断由令牌自己的 exp 完成）
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    # 什么时候被作废的。None 表示还活着；有值表示已退出登录或被轮换掉了
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        state = "已作废" if self.revoked_at else "有效"
        return f"<RefreshToken id={self.id} user_id={self.user_id} {state}>"
