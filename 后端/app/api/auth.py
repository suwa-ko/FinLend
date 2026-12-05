"""认证接口：注册、登录、续期、退出、查我是谁。

一条完整的使用流程：
1. POST /register  建账号
2. POST /login     登录，拿到两把票（短票 access_token + 长票 refresh_token）
3. GET  /me        带短票访问，确认票好使          <- 日常请求都这样
4. POST /refresh   短票快过期时，拿长票换一套新的    <- 用户无感续期
5. POST /logout    退出，让长票作废
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core import config
from app.core.config import ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS
from app.core.database import get_db
from app.core.roles import ROLE_BORROWER
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.user import (
    LoginRequest,
    MessageOut,
    RefreshTokenIn,
    RegisterRequest,
    TokenOut,
    UserOut,
)

# prefix 表示这个文件里所有接口的地址都自动加 /api/auth 前缀
# 所以下面写 "/register"，实际地址就是 POST /api/auth/register
router = APIRouter(prefix="/api/auth", tags=["认证"])


# ---------------- 内部小工具 ----------------

def _issue_tokens(db: Session, user: User, expires_at: datetime | None = None) -> TokenOut:
    """给某个用户签一套新票，并把长票的编号记进数据库。

    登录和续期都要发一套票，逻辑一样，所以抽成一个函数，避免两处各写一遍（改的时候容易漏）。
    """
    now = datetime.now(timezone.utc)
    deadline = expires_at or now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    issued = create_refresh_token(user.id, expires_at=deadline)
    access_token = create_access_token(user_id=user.id, role=user.role, session_key=issued.jti)

    # 记账：这张长票以后可以被精确地作废
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=issued.jti,
            expires_at=issued.expires_at,
        )
    )
    db.commit()

    return TokenOut(
        access_token=access_token,
        refresh_token=issued.token,
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,  # 配置里是分钟，给前端换成秒
        refresh_expires_in=int((deadline - now).total_seconds()),
        # 显式把数据库对象转成对外格式。直接写 user=user 也行，
        # 但显式转换最常见、最不容易出意外，读代码的人也一眼看懂
        user=UserOut.model_validate(user),
    )


def _bad_refresh(detail: str) -> HTTPException:
    """续期失败统一用 401。"""
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


# ---------------- 注册 ----------------

@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="注册新用户",
    responses={409: {"description": "用户名已被占用"}},
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """注册一个新账号。

    payload 里的数据已经过格式校验（够不够长、字符合不合法），
    所以这里只需要管业务：查重 -> 加密密码 -> 存库。
    """
    if config.SMS_MODE != "demo":
        raise HTTPException(410, "请使用支持短信验证的注册入口")
    user = add_user(db, payload)
    db.commit()
    return user


def add_user(db: Session, payload: RegisterRequest) -> User:
    # 第一步：查重。
    # 用户名在数据库里是 unique 的，重复插入数据库会直接抛异常（变成 500 错误），
    # 所以我们先查一下，能返回一句人能看懂的话。
    exists = db.scalar(select(User).where(User.username == payload.username))
    if exists is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="这个用户名已经被注册了",
        )

    # 第二步：建对象。注意存的是 hash_password 之后的哈希值，不是明文
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=ROLE_BORROWER,  # 自己注册的一律是普通借款人；管理员由 scripts/make_admin.py 提升
    )

    # 第三步：写进数据库
    db.add(user)  # 先放到「待保存」的篮子里
    db.flush()

    return user


# ---------------- 登录 ----------------

@router.post(
    "/login",
    response_model=TokenOut,
    summary="登录，换取两把令牌",
    responses={401: {"description": "用户名或密码不对"}},
)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """用用户名 + 密码换一套票（短票 + 长票）。"""
    return _issue_tokens(db, authenticate(db, payload))


def authenticate(db: Session, payload: LoginRequest) -> User:
    user = db.scalar(select(User).where(User.username == payload.username))

    # 注意这里把「用户不存在」和「密码不对」合并成同一句提示。
    # 不是偷懒，是故意的：如果分开提示，坏人就能拿这个接口挨个试出「哪些用户名存在」。
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码不对",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="这个账号已被禁用",
        )

    return user


# ---------------- 验票 ----------------

@router.get(
    "/me",
    response_model=UserOut,
    summary="查当前登录的是谁（需要令牌）",
    responses={401: {"description": "没带令牌或令牌无效"}},
)
def read_me(current_user: User = Depends(get_current_user)):
    """这个接口是「验票口」。

    它没有任何业务逻辑，唯一的作用是：证明你手上那张短票真的能换出一个人。
    以后所有需要登录的接口，参数里都会有一个 current_user = Depends(get_current_user)。
    """
    return current_user


# ---------------- 续期 ----------------

@router.post(
    "/refresh",
    response_model=TokenOut,
    summary="用长票换一套新票（会话续期）",
    responses={401: {"description": "长票无效、已过期、已作废或被用过"}},
)
def refresh_session(payload: RefreshTokenIn, db: Session = Depends(get_db)):
    """会话续期。

    前端在短票快过期（或收到 401）时调它，拿长票换一套新的，用户完全无感。

    这里用的是「一次性轮换」：每续期一次，旧长票立刻作废、发一张新的。
    好处是万一长票被偷了，小偷用一次之后旧票就废了，你下次续期会失败——
    你能立刻发现异常。如果是"一张长票用到 7 天"，被偷了就完全没人知道。
    """
    # 1) 验票：签名对不对、过没过期、是不是长票
    data = decode_refresh_token(payload.refresh_token)
    if data is None:
        raise _bad_refresh("续期令牌无效或已过期，请重新登录")

    # 2) 查账：这张票在数据库里有记录吗
    jti = data.get("jti")
    record = db.scalar(select(RefreshToken).where(RefreshToken.jti == jti))
    if record is None:
        raise _bad_refresh("续期令牌不存在，请重新登录")

    # 3) 这张票是不是已经作废了（退出登录过，或者已经被续期用掉了）
    if record.revoked_at is not None:
        raise _bad_refresh("这个续期令牌已经失效了（可能已退出登录或被用过），请重新登录")

    # 4) 再核对一下票里的用户和账本里记的用户是不是同一个人
    #    正常情况一定一致，这里只是防止有人拼凑数据
    try:
        sub_user_id = int(data["sub"])
    except (KeyError, TypeError, ValueError):
        raise _bad_refresh("续期令牌内容不合法")
    if sub_user_id != record.user_id:
        raise _bad_refresh("续期令牌数据不一致，请重新登录")

    # 5) 人要还在、还要能用
    user = db.get(User, record.user_id)
    if user is None:
        raise _bad_refresh("续期令牌对应的用户不存在")
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="这个账号已被禁用"
        )

    # 6) 轮换：把旧长票作废，然后发一套新的（_issue_tokens 里会一起提交）
    record.revoked_at = datetime.now(timezone.utc)
    return _issue_tokens(db, user, expires_at=record.expires_at.replace(tzinfo=timezone.utc))


# ---------------- 退出 ----------------

@router.post(
    "/logout",
    response_model=MessageOut,
    summary="退出登录（作废长票）",
)
def logout(payload: RefreshTokenIn, db: Session = Depends(get_db)):
    """退出登录：把这张长票作废，之后就再也换不出新票了。

    注意两个设计：
    1. 不需要带短票。短票过期了也应该能退出，不然用户被卡住。
    2. 重复调用也返回成功（幂等）。前端可以放心重试，不会报错。
    """
    data = decode_refresh_token(payload.refresh_token)

    # 票本来就无效/过期？那对「退出」这个目标来说结果一样：已经登出了
    if data is None:
        return MessageOut(detail="已退出登录")

    record = db.scalar(select(RefreshToken).where(RefreshToken.jti == data.get("jti")))
    if record is not None and record.revoked_at is None:
        record.revoked_at = datetime.now(timezone.utc)
        db.commit()

    return MessageOut(detail="已退出登录")
