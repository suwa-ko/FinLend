"""黑名单（管理端）。

三个接口，全部要求管理员：
    GET    /api/admin/blacklist              黑名单列表
    POST   /api/admin/blacklist              拉黑某个用户
    DELETE /api/admin/blacklist/{user_id}    解除某个用户的黑名单

业务逻辑都写在 app/services/blacklist.py 里，这里只负责：
收请求 -> 检查参数 -> 调服务层 -> 返回结果。
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.blacklist import BlacklistEntry
from app.models.user import User
from app.schemas.blacklist import BlacklistCreate, BlacklistOut
from app.services.blacklist import (
    add_to_blacklist,
    get_active_entry,
    remove_from_blacklist,
)
from app.services.message import MESSAGE_SYSTEM, create_message

router = APIRouter(prefix="/api/admin/blacklist", tags=["管理端-黑名单"])


def _to_out(entry: BlacklistEntry, username: str | None) -> BlacklistOut:
    return BlacklistOut(
        id=entry.id,
        user_id=entry.user_id,
        username=username,
        reason=entry.reason,
        is_active=entry.is_active,
        created_by=entry.created_by,
        created_at=entry.created_at,
        removed_at=entry.removed_at,
    )


@router.get(
    "",
    response_model=list[BlacklistOut],
    summary="黑名单列表",
)
def list_blacklist(
    include_removed: bool = Query(
        default=False, description="是否连已解除的记录一起返回"
    ),
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    # 一次查询把黑名单和用户名一起取出来（join），避免前端还要按 user_id 再查名字
    stmt = (
        select(BlacklistEntry, User.username)
        .join(User, User.id == BlacklistEntry.user_id)
        .order_by(BlacklistEntry.id.desc())
    )
    if not include_removed:
        stmt = stmt.where(BlacklistEntry.is_active.is_(True))

    rows = db.execute(stmt).all()
    return [_to_out(entry, username) for entry, username in rows]


@router.post(
    "",
    response_model=BlacklistOut,
    status_code=status.HTTP_201_CREATED,
    summary="把用户加入黑名单",
    responses={
        400: {"description": "不能把自己拉黑"},
        404: {"description": "用户不存在"},
        409: {"description": "这个用户已经在黑名单里了"},
    },
)
def create_blacklist(
    payload: BlacklistCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, payload.user_id)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在"
        )

    # 防呆：管理员把自己拉黑了，就没人能操作后台了
    if target.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="不能把自己拉黑"
        )

    if get_active_entry(db, target.id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="这个用户已经在黑名单里了"
        )

    entry = add_to_blacklist(
        db, user_id=target.id, reason=payload.reason, operator_id=current_user.id
    )

    # 顺手给他发一条站内消息说明原因——这就是两个预留函数（黑名单 + 消息）的协作。
    # 账务模块以后也会用同一个 create_message 发审批结果，逻辑只有一份。
    create_message(
        target.id,
        MESSAGE_SYSTEM,
        "你已被列入黑名单",
        f"原因：{payload.reason}。如有疑问请联系管理员。",
        db=db,
    )
    db.commit()

    return _to_out(entry, target.username)


@router.delete(
    "/{user_id}",
    response_model=BlacklistOut,
    summary="解除黑名单",
    responses={404: {"description": "这个用户不在黑名单里"}},
)
def delete_blacklist(
    user_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    entry = get_active_entry(db, user_id)
    if entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="这个用户不在黑名单里"
        )

    entry = remove_from_blacklist(db, entry, operator_id=current_user.id)
    user = db.get(User, user_id)
    return _to_out(entry, user.username if user is not None else None)
