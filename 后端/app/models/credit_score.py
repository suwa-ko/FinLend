"""模拟信用评分记录表。

【重要声明】
    这里的分数是「按规则算出来的模拟值」，不接入任何真实征信系统，
    也不代表任何真实信用状况。纯粹是课程设计里的一个演示功能。

为什么要保留历史（每次重算插一条新记录，而不是覆盖）？
    因为「分数从 620 涨到 680」这个过程本身能展示用户行为的影响，
    报表里画个趋势图很好看。查当前分数就取最新那条。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# 四个等级
LEVEL_EXCELLENT = "excellent"  # 优秀
LEVEL_GOOD = "good"  # 良好
LEVEL_FAIR = "fair"  # 一般
LEVEL_POOR = "poor"  # 较差

LEVEL_LABELS = {
    LEVEL_EXCELLENT: "优秀",
    LEVEL_GOOD: "良好",
    LEVEL_FAIR: "一般",
    LEVEL_POOR: "较差",
}


class CreditScore(Base):
    __tablename__ = "credit_scores"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # 分数，约定范围 300 ~ 850（和很多真实评分体系区间一致，纯属教学模仿）
    score: Mapped[int] = mapped_column(Integer, nullable=False)

    # 等级：excellent / good / fair / poor
    level: Mapped[str] = mapped_column(String(20), nullable=False)

    # 算分明细，存成 JSON 字符串，例如：
    # [{"item": "基础分", "delta": 600, "note": "所有账号的起点"}, ...]
    detail: Mapped[str] = mapped_column(Text, nullable=False)

    # 这次算分的时间（也是「历史」的排序依据）
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        return f"<CreditScore user_id={self.user_id} score={self.score} level={self.level}>"
