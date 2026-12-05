"""密码 + 令牌处理。

这里管两件事：
1. 密码：哈希存储、校验（注册和登录用）
2. 令牌（JWT）：客户端拿着它证明「我是谁」

本项目有**两种**令牌，长得很像但用途完全不同，靠 type 字段区分：

    access_token   短票，2 小时，每次请求都带，用来证明身份
    refresh_token  长票，7 天，只在续期时用一次，用来换一套新票

为什么要区分？如果不加 type 标记，坏人拿长票（7 天有效期）就能直接当短票访问接口，
「短票 2 小时过期」这个安全设计就白做了。所以两边的验证函数都会检查类型，对不上就拒绝。

JWT 打个比方：
    它就像一张写着名字和身份的票，票尾有学校的钢印（签名）。
    保安只看钢印对不对、票过期没有，不用跑去教务处查你是谁。
    服务端不存登录会话，只验票——所以这个项目不需要 Redis。
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    JWT_ALGORITHM,
    JWT_SECRET,
    REFRESH_TOKEN_EXPIRE_DAYS,
)


# ============ 一、密码 ============


def hash_password(plain_password: str) -> str:
    """把明文密码变成哈希字符串。

    注意：同一个密码每次调用，得到的结果都不一样（每次都随机加盐），
    这是正常的，也是更安全的做法。判断密码对不对要用 verify_password，不能用等号比。
    """
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """检查密码对不对。"""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        # 数据库里的哈希格式不对（比如被手工改坏了），当作密码错误处理，别让接口直接 500
        return False


# ============ 二、底层：编码和解码 ============


def _decode(token: str) -> dict | None:
    """只管「签名对不对、过没过期」。类型检查交给下面的两个函数。"""
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        # 过期、被篡改、格式乱写，都归到这里
        return None


# ============ 三、短票（access token） ============


def create_access_token(user_id: int, role: str, expires_minutes: int | None = None, *,
                        session_key: str | None = None) -> str:
    """签发一个短票。

    expires_minutes 不传就用配置里的 120 分钟；
    传负数就会造出一个「已经过期」的票——测试过期场景时用得上。
    """
    minutes = ACCESS_TOKEN_EXPIRE_MINUTES if expires_minutes is None else expires_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),  # subject：这张票是谁的。JWT 规范要求这里是字符串
        "role": role,  # 顺手把角色带上，前端可以据此显示不同菜单
        "type": "access",  # 标记类型：这是短票
        "sid": session_key,
        "iat": now,  # issued at：签发时间
        "exp": now + timedelta(minutes=minutes),  # expire：过期时间
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """验证一个短票。签名不对、过期、或者它根本不是短票，都返回 None。"""
    payload = _decode(token)
    if payload is None or payload.get("type") != "access":
        return None
    return payload


# ============ 四、长票（refresh token） ============


@dataclass(frozen=True)
class IssuedRefreshToken:
    """签发长票的结果：令牌本身 + 它的编号 + 过期时间。

    返回一个小对象而不是一堆元组，是为了调用方能一眼看出哪个是哪个
    （tuple 拆包很容易搞错顺序，这种细节最容易埋 bug）。
    """

    token: str
    jti: str
    expires_at: datetime


def create_refresh_token(user_id: int, expires_days: int | None = None, *,
                         expires_at: datetime | None = None) -> IssuedRefreshToken:
    """签发一个长票。

    expires_days 不传就用配置里的 7 天；传负数可以造出「已过期」的长票来测测试。
    """
    days = REFRESH_TOKEN_EXPIRE_DAYS if expires_days is None else expires_days
    now = datetime.now(timezone.utc)
    expires_at = expires_at or now + timedelta(days=days)
    jti = uuid.uuid4().hex  # 这张票的唯一编号，作废时要靠它在数据库里找到对应记录

    payload = {
        "sub": str(user_id),
        "jti": jti,
        "type": "refresh",  # 标记类型：这是长票
        "iat": now,
        "exp": expires_at,
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return IssuedRefreshToken(token=token, jti=jti, expires_at=expires_at)


def decode_refresh_token(token: str) -> dict | None:
    """验证一个长票。签名不对、过期、或者它根本不是长票，都返回 None。"""
    payload = _decode(token)
    if payload is None or payload.get("type") != "refresh":
        return None
    return payload
