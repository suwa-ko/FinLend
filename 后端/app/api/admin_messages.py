"""站内消息（管理端）。

两个接口，都要求管理员：
    POST /api/admin/messages            给指定用户发一条
    POST /api/admin/messages/broadcast  给所有正常账号群发公告

底层都调用 app/services/message.py 里的 create_message()——
和账务同学用的是同一个函数，逻辑只有一份。
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.message import (
    BroadcastCreate,
    BroadcastOut,
    MessageCreate,
    MessageOut,
)
from app.services.message import create_message

router = APIRouter(prefix="/api/admin/messages", tags=["管理端-站内消息"])


@router.post(
    "",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
    summary="给指定用户发一条消息",
    responses={404: {"description": "收件人不存在"}},
)
def send_message(
    payload: MessageCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, payload.user_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="收件人不存在"
        )

    message = create_message(
        target.id,
        payload.type,
        payload.title,
        payload.content,
        db=db,
    )
    db.commit()
    return message


@router.post(
    "/broadcast",
    response_model=BroadcastOut,
    summary="给所有正常账号群发公告",
)
def broadcast_message(
    payload: BroadcastCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """给所有未被禁用的账号各发一条，统一提交。"""
    users = db.scalars(select(User).where(User.is_active.is_(True))).all()

    for user in users:
        create_message(
            user.id,
            payload.type,
            payload.title,
            payload.content,
            db=db,
        )

    db.commit()
    return BroadcastOut(sent=len(users))
