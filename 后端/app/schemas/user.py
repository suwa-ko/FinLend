"""接口对外的「数据格式」，也就是别人调我们接口时看到的样子。

大白话：
- RegisterRequest = 前端注册时要传什么（用户名、密码）
- LoginRequest    = 前端登录时要传什么
- UserOut         = 我们返回什么（id、用户名、角色……但绝不包含密码）
- TokenOut        = 登录/续期成功后返回什么（两把令牌 + 有效期 + 用户信息）
- RefreshTokenIn  = 续期、退出时要传什么（把长票递过来）
- MessageOut      = 只返回一句话的接口用这个（比如「已退出登录」）

为什么要单独定义，不直接把数据库对象扔回去：
1. 安全。User 表里有 password_hash，直接返回就泄露了。
2. 校验。传进来的数据先过一遍格式检查，不合格直接打回（422），业务代码里不用再写一堆 if。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterRequest(BaseModel):
    """注册请求体。"""

    username: str = Field(
        min_length=3,
        max_length=32,
        pattern=r"^[A-Za-z0-9_]+$",
        description="3~32 位，只能是字母、数字、下划线",
        examples=["alice"],
    )
    password: str = Field(
        min_length=6,
        max_length=64,
        description="至少 6 位",
        examples=["123456"],
    )

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        # bcrypt 算法只认前 72 个「字节」。中文一个字占 3 个字节，
        # 所以中文密码超过 24 个字就会出问题，这里提前拦下来给人话提示。
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码太长了，按字节算不能超过 72（纯中文大概 24 个字以内）")
        return value


class LoginRequest(BaseModel):
    """登录请求体。

    注意：这里故意不检查密码长度、也不检查用户名格式。
    为什么？因为登录时「密码太短」应该回 401（密码不对），
    而不是 422（参数格式错）。用户输错密码时，我们不该教他密码该多长。
    """

    username: str = Field(min_length=1, max_length=32, examples=["alice"])
    password: str = Field(min_length=1, max_length=64, examples=["123456"])


class ChangePasswordRequest(BaseModel):
    """修改密码请求体。"""

    old_password: str = Field(
        min_length=1,
        max_length=64,
        description="当前密码",
        examples=["123456"],
    )
    new_password: str = Field(
        min_length=6,
        max_length=64,
        description="新密码，至少 6 位，且不能和当前密码相同",
        examples=["newpass888"],
    )

    @field_validator("new_password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        # 和注册时一样：bcrypt 只认前 72 个字节
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码太长了，按字节算不能超过 72（纯中文大概 24 个字以内）")
        return value


class UserOut(BaseModel):
    """返回给前端的用户信息。注意：没有 password，也没有 password_hash。"""

    # from_attributes=True 的意思是：可以直接把数据库对象（User）塞进来，它会自己按字段名取值
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    is_active: bool
    created_at: datetime


class TokenOut(BaseModel):
    """登录 / 续期成功后返回给前端的两把票。

    前端的用法：
    - 每次请求带上短票：Authorization: Bearer <access_token>
    - 短票过期（接口返回 401）时，用长票去 POST /api/auth/refresh 换一套新的
    - 长票也要存好，退出登录时要塞给 /api/auth/logout 让它作废
    """

    access_token: str = Field(description="短票，每次请求都带，2 小时过期")
    refresh_token: str = Field(description="长票，只用来续期，7 天过期")
    token_type: str = "bearer"
    expires_in: int = Field(description="短票多少秒后过期")
    refresh_expires_in: int = Field(description="长票多少秒后过期")
    user: UserOut


class RefreshTokenIn(BaseModel):
    """续期和退出时，把长票递过来。"""

    refresh_token: str = Field(min_length=1, description="登录时拿到的 refresh_token")


class MessageOut(BaseModel):
    """只返回一句话的接口用这个。"""

    detail: str
