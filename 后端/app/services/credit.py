"""模拟信用评分服务层（规则引擎）。

==================== 给账务同学的使用说明 ====================

    from app.services.credit import recalculate_credit_score

    # 还款成功后，刷新一下这个人的信用分
    recalculate_credit_score(user.id)

    # 逾期了，也刷新一下（以后规则里加上「逾期扣分」，这行代码就不用改了）
    recalculate_credit_score(user.id, db=db)

这个函数会自己 commit，调用完不用再 commit。

=============================================================

【重要声明】所有分数都是按规则算出来的模拟值，不接入任何真实征信系统。

算分规则（每一项都会出现在返回的 breakdown 里，让用户看得懂为什么是这个分）：

    基础分                          600
    完成模拟实名                   +50
    填了昵称                       +10
    绑定了手机号                   +10
    上传了头像                     +10
    注册满 7 天                    +20
    被列入黑名单        直接压到 300 分（不再算加分项）

最后把结果夹在 300 ~ 850 之间。
"""

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.credit_score import (
    LEVEL_EXCELLENT,
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_POOR,
    CreditScore,
)
from app.models.user import User
from app.models.user_profile import VERIFY_VERIFIED, UserProfile
from app.services.blacklist import is_blacklisted

# ---------- 分数与规则参数（想调规则只改这里） ----------

MIN_SCORE = 300
MAX_SCORE = 850
BASE_SCORE = 600

BONUS_VERIFIED = 50  # 完成模拟实名
BONUS_NICKNAME = 10  # 填了昵称
BONUS_PHONE = 10  # 绑了手机号
BONUS_AVATAR = 10  # 传了头像
BONUS_ACCOUNT_AGE = 20  # 注册满 7 天
ACCOUNT_AGE_DAYS = 7

BLACKLIST_SCORE = 300  # 进黑名单后的分数

# 等级划分
LEVEL_THRESHOLDS = [
    (750, LEVEL_EXCELLENT),
    (650, LEVEL_GOOD),
    (550, LEVEL_FAIR),
]


def _days_since(moment: datetime) -> int:
    """算「从那一刻到现在过了多少天」。

    注意这里的小坑：数据库里存的是「不带时区的 UTC 时间」，
    而 datetime.now(timezone.utc) 是带时区的，两者不能直接相减（会报错）。
    所以要先看对方有没有时区，把两边统一。
    """
    now = datetime.now(timezone.utc)
    if moment.tzinfo is None:
        now = now.replace(tzinfo=None)
    return max((now - moment).days, 0)


def _level_of(score: int) -> str:
    for threshold, level in LEVEL_THRESHOLDS:
        if score >= threshold:
            return level
    return LEVEL_POOR


def _build_breakdown(
    user: User,
    profile: UserProfile | None,
    blacklisted: bool,
) -> tuple[int, list[dict]]:
    """核心：算出分数，并列出每一项的依据。"""

    items: list[dict] = [
        {"item": "基础分", "delta": BASE_SCORE, "note": "所有账号的起点"}
    ]
    score = BASE_SCORE

    # 黑名单是「一票否决」：直接压到最低分，后面的加分项也不用算了
    if blacklisted:
        items.append(
            {
                "item": "黑名单",
                "delta": BLACKLIST_SCORE - score,
                "note": "被列入黑名单，分数直接压到最低",
            }
        )
        return BLACKLIST_SCORE, items

    # 1) 模拟实名
    if profile is not None and profile.verify_status == VERIFY_VERIFIED:
        score += BONUS_VERIFIED
        items.append(
            {
                "item": "完成模拟实名",
                "delta": BONUS_VERIFIED,
                "note": "身份可信度提升",
            }
        )
    else:
        items.append({"item": "模拟实名", "delta": 0, "note": "未完成，无加分"})

    # 2) 昵称
    if profile is not None and profile.nickname:
        score += BONUS_NICKNAME
        items.append({"item": "填写昵称", "delta": BONUS_NICKNAME, "note": "资料完善"})
    else:
        items.append({"item": "填写昵称", "delta": 0, "note": "未填写"})

    # 3) 手机号
    if profile is not None and profile.phone:
        score += BONUS_PHONE
        items.append({"item": "绑定手机号", "delta": BONUS_PHONE, "note": "资料完善"})
    else:
        items.append({"item": "绑定手机号", "delta": 0, "note": "未绑定"})

    # 4) 头像
    if profile is not None and profile.avatar_url:
        score += BONUS_AVATAR
        items.append({"item": "上传头像", "delta": BONUS_AVATAR, "note": "资料完善"})
    else:
        items.append({"item": "上传头像", "delta": 0, "note": "未上传"})

    # 5) 账号年龄
    days = _days_since(user.created_at)
    if days >= ACCOUNT_AGE_DAYS:
        score += BONUS_ACCOUNT_AGE
        items.append(
            {
                "item": f"注册满 {ACCOUNT_AGE_DAYS} 天",
                "delta": BONUS_ACCOUNT_AGE,
                "note": f"已注册 {days} 天",
            }
        )
    else:
        items.append(
            {
                "item": f"注册满 {ACCOUNT_AGE_DAYS} 天",
                "delta": 0,
                "note": f"当前只注册了 {days} 天",
            }
        )

    # 夹在合法区间内（以后规则改多了，防止算出 900 这种离谱分数）
    score = max(MIN_SCORE, min(MAX_SCORE, score))
    return score, items


def _recalculate(db: Session, user_id: int) -> CreditScore:
    user = db.get(User, user_id)
    if user is None:
        raise ValueError(f"用户不存在：user_id={user_id}")

    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    blacklisted = is_blacklisted(user_id, db=db)

    score, items = _build_breakdown(user, profile, blacklisted)

    record = CreditScore(
        user_id=user_id,
        score=score,
        level=_level_of(score),
        # ensure_ascii=False：让中文原样存进数据库，用 db_info 看得懂
        detail=json.dumps(items, ensure_ascii=False),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


# ==================== 对外函数（账务模块会用这个） ====================


def recalculate_credit_score(user_id: int, db: Session | None = None) -> CreditScore:
    """重新计算某个用户的模拟信用分，并返回这次算出的记录。

    两种调用方式：

        recalculate_credit_score(user.id)          # 自己开会话（写脚本方便）
        recalculate_credit_score(user.id, db=db)   # 复用接口里的会话（推荐）

    什么时候该调？
        - 用户完成实名、改完资料之后（本模块的接口里已经调了）
        - 用户还款成功 / 逾期之后（账务模块调，等你同学那边接上）
    """
    if db is not None:
        return _recalculate(db, user_id)

    with SessionLocal() as session:
        return _recalculate(session, user_id)
