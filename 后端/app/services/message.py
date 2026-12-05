"""站内消息服务层。

这个文件是「给另一个同学（账务模块）预留接口」的第二个地方。

==================== 给账务同学的使用说明 ====================

    from app.services.message import create_message

    # 审批通过时，顺手给他发一条通知
    create_message(
        user.id,
        "approval",
        "借款申请已通过",
        f"你的借款申请 #{application_id} 已通过审核，请尽快签约。",
    )

    # 放款成功时
    create_message(user.id, "system", "放款成功", "款项已模拟划入你的账户余额。")

    # 还款提醒时
    create_message(user.id, "repayment", "还款提醒", "你的第 3 期还款还有 2 天到期。")

三个参数顺序就是你们约定的那个：user_id, type, title, content。

传入 db 时，由调用方提交或回滚。省略 db 时，本函数提交独立事务。

msg_type 的取值建议用下面的常量，前端好统一处理：
    system     系统通知
    approval   审批结果
    repayment  还款提醒

=============================================================
"""

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.message import Message

# 三种消息类型（前端可以按这个分组显示、换不同图标）
MESSAGE_SYSTEM = "system"
MESSAGE_APPROVAL = "approval"
MESSAGE_REPAYMENT = "repayment"

MESSAGE_LABELS = {
    MESSAGE_SYSTEM: "系统通知",
    MESSAGE_APPROVAL: "审批结果",
    MESSAGE_REPAYMENT: "还款提醒",
}

ALL_MESSAGE_TYPES = (MESSAGE_SYSTEM, MESSAGE_APPROVAL, MESSAGE_REPAYMENT)


def _save(db: Session, user_id: int, msg_type: str, title: str, content: str) -> Message:
    message = Message(
        user_id=user_id,
        type=msg_type,
        title=title,
        content=content,
        is_read=False,
    )
    db.add(message)
    db.flush()
    return message


# ==================== 对外函数（账务模块会用这个） ====================


def create_message(
    user_id: int,
    type: str,  # noqa: A002  这里刻意叫 type，为了和约定的签名完全一致
    title: str,
    content: str,
    db: Session | None = None,
) -> Message:
    """给某个用户发一条站内消息，返回这条消息对象。

    两种调用方式：

        create_message(user_id, "system", "标题", "正文")          # 自己开会话
        create_message(user_id, "system", "标题", "正文", db=db)   # 复用接口里的会话

    参数 type 建议用 MESSAGE_SYSTEM / MESSAGE_APPROVAL / MESSAGE_REPAYMENT 这三个常量。

    为什么这里不像 is_blacklisted 那样「不抛异常」？
    因为发消息是一个「动作」，不是「查询」。用户 id 传错了应该立刻暴露出来，
    而不是悄悄发不出去、以后谁也查不到为什么没收到通知。
    """
    # 参数名 type 会遮住内置的 type()，只在函数内部影响，这里是刻意的（为了签名一致）
    msg_type = (type or "").strip() or MESSAGE_SYSTEM
    safe_title = (title or "").strip() or "（无标题）"
    safe_content = (content or "").strip() or "（无内容）"

    if db is not None:
        return _save(db, user_id, msg_type, safe_title, safe_content)

    with SessionLocal() as session:
        message = _save(session, user_id, msg_type, safe_title, safe_content)
        session.commit()
        return message
