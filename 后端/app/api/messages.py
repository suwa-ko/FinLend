"""站内消息（借款人端）。

三个接口，都要登录：
    GET  /api/messages              我的消息列表（可以只看未读）
    GET  /api/messages/unread-count 我有没有新消息（前端小红点）
    POST /api/messages/{id}/read    把某条标记为已读

安全要点：查消息、改消息都必须限定 user_id = 当前用户，
否则 A 用户就能读 B 用户的消息（这叫「越权」）。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.message import Message
from app.models.user import User
from app.schemas.message import MessageOut, UnreadCountOut

router = APIRouter(prefix="/api/messages", tags=["站内消息"])


@router.get("", response_model=list[MessageOut], summary="我的消息列表")
def list_my_messages(
    only_unread: bool = Query(default=False, description="只看未读"),
    limit: int = Query(default=50, ge=1, le=100, description="最多返回几条"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # 注意 where 里一定有 user_id == 当前用户，这是防越权的第一道门
    stmt = select(Message).where(Message.user_id == current_user.id)
    if only_unread:
        stmt = stmt.where(Message.is_read.is_(False))
    stmt = stmt.order_by(Message.id.desc()).limit(limit)

    return db.scalars(stmt).all()


@router.get("/unread-count", response_model=UnreadCountOut, summary="未读消息数")
def unread_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # count(*) 交给数据库算，不要把所有消息查出来再 len()，那样数据多了会很慢
    count = db.scalar(
        select(func.count())
        .select_from(Message)
        .where(Message.user_id == current_user.id, Message.is_read.is_(False))
    )
    return UnreadCountOut(unread=count or 0)


@router.post(
    "/{message_id}/read",
    response_model=MessageOut,
    summary="把某条消息标记为已读",
    responses={404: {"description": "消息不存在，或者不是你的"}},
)
def mark_as_read(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    message = db.get(Message, message_id)

    # 「不是你的消息」也返回 404，不返回 403。
    # 因为 403 等于告诉对方「这条消息存在，只是不属于你」——
    # 那他就知道系统里有多少条别人的消息了。这叫「不泄露存在性」。
    if message is None or message.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="消息不存在"
        )

    # 已经是已读就不用重复改，保持幂等
    if not message.is_read:
        message.is_read = True
        message.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(message)

    return message
