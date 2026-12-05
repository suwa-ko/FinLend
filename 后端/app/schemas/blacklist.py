"""黑名单相关的数据格式。

BlacklistCreate    管理端拉黑某人时传什么
BlacklistOut       黑名单记录返回什么（带用户名，方便管理端显示）
BlacklistStatusOut 借款人查「我是不是被拉黑了」返回什么
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BlacklistCreate(BaseModel):
    user_id: int = Field(ge=1, description="要拉黑的用户 id", examples=[2])
    reason: str = Field(
        min_length=2,
        max_length=255,
        description="拉黑原因（会展示给本人看，写清楚一点）",
        examples=["模拟逾期未还，多次催收未响应"],
    )


class BlacklistOut(BaseModel):
    """一条黑名单记录。username 是为了让管理端不用再查一次用户表。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    username: str | None = None
    reason: str
    is_active: bool
    created_by: int | None
    created_at: datetime
    removed_at: datetime | None


class BlacklistStatusOut(BaseModel):
    """「我是不是被拉黑了」的返回。"""

    is_blacklisted: bool
    reason: str | None = Field(default=None, description="被拉黑的原因，没被拉黑时为空")
    blacklisted_at: datetime | None = Field(
        default=None, description="什么时候被拉黑的，没被拉黑时为空"
    )
