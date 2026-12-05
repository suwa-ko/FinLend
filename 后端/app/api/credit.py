"""模拟信用评分接口。

两个接口，都要登录：
    GET  /api/users/me/credit-score               看我的分（没有就当场算一次）
    POST /api/users/me/credit-score/recalculate   重新算一次

【重要声明】分数是按规则算出来的模拟值，不接入任何真实征信系统。
"""

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.credit_score import LEVEL_LABELS, CreditScore
from app.models.user import User
from app.schemas.credit import CreditBreakdownItem, CreditScoreOut
from app.services.credit import recalculate_credit_score

router = APIRouter(prefix="/api/users", tags=["模拟信用评分"])


def _to_out(record: CreditScore) -> CreditScoreOut:
    """把数据库记录转成对外的格式（把 JSON 字符串还原成列表）。"""
    raw_items = json.loads(record.detail) if record.detail else []
    return CreditScoreOut(
        user_id=record.user_id,
        score=record.score,
        level=record.level,
        level_label=LEVEL_LABELS.get(record.level, record.level),
        breakdown=[CreditBreakdownItem(**item) for item in raw_items],
        computed_at=record.created_at,
    )


@router.get(
    "/me/credit-score",
    response_model=CreditScoreOut,
    summary="我的模拟信用分（没有就自动算一次）",
)
def read_my_credit_score(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """取最新一次算分结果。

    如果这个人从来没算过，就当场算一次并存下来——
    这样前端不用关心「第一次访问要不要先初始化」。
    """
    record = db.scalar(
        select(CreditScore)
        .where(CreditScore.user_id == current_user.id)
        .order_by(CreditScore.id.desc())
        .limit(1)
    )

    if record is None:
        record = recalculate_credit_score(current_user.id, db=db)

    return _to_out(record)


@router.post(
    "/me/credit-score/recalculate",
    response_model=CreditScoreOut,
    summary="重新计算我的模拟信用分",
)
def recalculate_my_credit_score(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """强制重算一次（比如刚改完资料、刚完成实名，想立刻看到新分数）。"""
    return _to_out(recalculate_credit_score(current_user.id, db=db))
