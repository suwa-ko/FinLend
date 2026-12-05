"""站内消息的数据格式。

MessageBody      标题和正文的公共部分
MessageCreate    管理端给「指定用户」发消息
BroadcastCreate  管理端群发公告（不需要 user_id）
MessageOut       返回给前端的一条消息
UnreadCountOut   未读数（前端小红点用）
BroadcastOut     群发结果
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.services.message import MESSAGE_SYSTEM


class MessageBody(BaseModel):
    """标题 + 正文，发消息和群发公告共用。"""

    type: str = Field(
        default=MESSAGE_SYSTEM,
        max_length=20,
        description="消息类型：system（系统）/ approval（审批）/ repayment（还款）",
        examples=["system"],
    )
    title: str = Field(
        min_length=1,
        max_length=100,
        description="标题",
        examples=["你已被列入黑名单"],
    )
    content: str = Field(
        min_length=1,
        max_length=2000,
        description="正文",
        examples=["原因：模拟逾期未还。如有疑问请联系管理员。"],
    )


class MessageCreate(MessageBody):
    """给指定用户发消息。"""

    user_id: int = Field(ge=1, description="收件人的用户 id", examples=[2])


class BroadcastCreate(MessageBody):
    """群发公告，不需要指定用户。"""


class MessageOut(BaseModel):
    """一条消息。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    type: str
    title: str
    content: str
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class UnreadCountOut(BaseModel):
    """未读消息数。"""

    unread: int


class BroadcastOut(BaseModel):
    """群发结果。"""

    sent: int = Field(description="一共发出多少条")
