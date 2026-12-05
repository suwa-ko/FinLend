"""模拟信用评分的数据格式。

CreditBreakdownItem  一条算分依据（加分项 / 减分项）
CreditScoreOut       分数 + 等级 + 明细
"""

from datetime import datetime

from pydantic import BaseModel, Field


class CreditBreakdownItem(BaseModel):
    """一条算分依据。"""

    item: str = Field(description="项目名，例如「完成模拟实名」")
    delta: int = Field(description="这一项加了多少分（0 表示没加上，负数表示扣分）")
    note: str = Field(description="一句人话解释")


class CreditScoreOut(BaseModel):
    """返回给前端的评分结果。"""

    user_id: int
    score: int = Field(description="模拟信用分，范围 300~850")
    level: str = Field(description="等级：excellent / good / fair / poor")
    level_label: str = Field(description="等级中文：优秀 / 良好 / 一般 / 较差")
    breakdown: list[CreditBreakdownItem] = Field(description="算分明细，让用户看懂为什么是这个分")
    computed_at: datetime = Field(description="这次算分的时间")
