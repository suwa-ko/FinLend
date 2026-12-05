"""黑名单服务层。

这个文件是「给另一个同学（账务模块）预留接口」的地方，也是本项目的分层示范：

    接口层 (app/api/*)      只管收请求、返回结果
    服务层 (app/services/*) 管业务逻辑，可以被任何地方调用
    模型层 (app/models/*)   管数据表

为什么要单独一层？因为账务模块是在**他自己的 Python 代码里**判断黑名单的，
他不是调 HTTP 接口，而是直接 import 一个函数。把函数放在服务层，
接口和别人的代码都能用同一份逻辑，不会出现「接口判断一套、他判断另一套」。

==================== 给账务同学的使用说明 ====================

    from app.services.blacklist import is_blacklisted

    # 在借款申请、放款等任何需要校验的地方：
    if is_blacklisted(user.id):
        raise HTTPException(status_code=403, detail="你在黑名单里，暂时不能借款")

就这么两行，不用管黑名单表长什么样，也不用写 SQL。

如果是在接口函数里调用，建议把你手上的 db 传进去，省一次数据库连接：

    if is_blacklisted(user.id, db=db):
        ...

=============================================================
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.blacklist import BlacklistEntry
from app.models.user import User


def _find_active_entry(db: Session, user_id: int) -> BlacklistEntry | None:
    """内部工具：找这个用户「还在生效」的那条黑名单记录。"""
    return db.scalar(
        select(BlacklistEntry).where(
            BlacklistEntry.user_id == user_id,
            BlacklistEntry.is_active.is_(True),
        )
    )


# ==================== 对外函数（账务模块会用这个） ====================


def is_blacklisted(user_id: int, db: Session | None = None) -> bool:
    """这个用户在黑名单里吗？True = 在，False = 不在。

    两种调用方式都支持：

        is_blacklisted(user_id)          # 自己开一个数据库会话，写脚本时方便
        is_blacklisted(user_id, db=db)   # 复用接口里现有的会话，推荐

    注意设计上的一点：这里【不抛异常】。
    「在黑名单里」是一种正常的业务状态，不是程序错误。
    要不要拒绝这次借款，由调用方（账务模块）自己决定——
    也许他只是想提示一下，也许要直接拦掉，我们不该替人家决定。
    """
    if db is not None:
        return _find_active_entry(db, user_id) is not None

    # 没传 db 就自己开一个，用完自动关
    with SessionLocal() as session:
        return _find_active_entry(session, user_id) is not None


def get_active_entry(db: Session, user_id: int) -> BlacklistEntry | None:
    """拿到生效中的黑名单记录（没有就返回 None）。"""
    return _find_active_entry(db, user_id)


def add_to_blacklist(
    db: Session, user_id: int, reason: str, operator_id: int | None = None
) -> BlacklistEntry:
    """添加名单记录。调用方检查是否重复，并负责提交事务。"""
    entry = BlacklistEntry(
        user_id=user_id,
        reason=reason,
        created_by=operator_id,
        is_active=True,
    )
    db.add(entry)
    db.flush()
    return entry


def remove_from_blacklist(
    db: Session, entry: BlacklistEntry, operator_id: int | None = None
) -> BlacklistEntry:
    """解除一条黑名单记录（标记成失效，不删行）。"""
    entry.is_active = False
    entry.removed_by = operator_id
    entry.removed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(entry)
    return entry


def find_user_by_username(db: Session, username: str) -> User | None:
    """按用户名找人（演示脚本用，接口层一般用 user_id）。"""
    return db.scalar(select(User).where(User.username == username))
