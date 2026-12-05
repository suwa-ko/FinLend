"""「必须登录才能访问」的依赖。

大白话：
在接口参数里写上 current_user: User = Depends(get_current_user)，
这个接口就自动变成「进门要验票」。没带票、票是假的、票过期了，都被挡在门外。

它是整套权限系统的地基：第 5 步做「角色权限」时，
会在它上面再套一层「必须是管理员才能进」。
"""

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.roles import ROLE_ADMIN
from app.core.security import decode_access_token
from app.models.user import User
from app.models.refresh_token import RefreshToken

# 这一行负责从请求头里把 "Authorization: Bearer xxxxx" 的 xxxxx 抠出来。
# auto_error=False 的意思是：没带头的时候别自己报错，交给我来处理，
# 这样我能返回一句中文提示，而不是 FastAPI 的默认英文。
# 顺带效果：/docs 页面右上角会出现一个绿色小锁按钮，可以点进去贴令牌。
bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    """统一构造 401 错误（401 = 你没证明你是谁）。"""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},  # 这是 HTTP 规范要求的响应头
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """从令牌里认出当前用户。认不出来就抛 401。"""

    # 第一种情况：压根没带令牌
    if credentials is None:
        raise _unauthorized("没有登录，请先调用 POST /api/auth/login 拿到令牌")

    # 第二种情况：令牌是假的 / 过期的 / 被改过的
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise _unauthorized("令牌无效或已过期，请重新登录")

    # 第三种情况：令牌是真的，但里面的用户 id 取不出来或不是数字
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise _unauthorized("令牌内容不合法")

    # 票是真的，但人不一定还在。比如账号被删了、令牌是别人伪造的历史遗留
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized("令牌对应的用户不存在")

    # 账号被管理员禁用了（403 = 我知道你是谁，但不让你进）
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="这个账号已被禁用",
        )

    session = db.scalar(select(RefreshToken).where(
        RefreshToken.jti == payload.get("sid"),
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.expires_at > datetime.now(timezone.utc),
    ))
    if session is None:
        raise _unauthorized("会话已失效，请重新登录")

    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """在「必须登录」的基础上，再要求角色是管理员。

    用法和 get_current_user 一样，只是换个函数名：
        def some_admin_api(current_user: User = Depends(require_admin)):

    注意：这里判断的是「数据库里当前的角色」，不是令牌里那份签发时的快照。
    所以把一个用户提升成管理员之后，他不用重新登录就立刻有权限。
    这是有意设计的：权限变更要实时生效。
    """
    if current_user.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="这个接口只有管理员能用",
        )
    return current_user
