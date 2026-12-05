"""用户资料表（含模拟实名信息）。

大白话：为什么资料单独一张表，不直接塞进 users 表？
    1. users 表管「登录相关的」（用户名、密码、角色），改它的次数越少越安全。
    2. 资料以后还会长（头像、邮箱、地址……），单独一张表改起来不用动登录逻辑。
    3. 这叫「一对一关系」：一个用户对应一条资料，靠 user_id 挂钩。

关于模拟实名的安全底线（很重要）：
    1. 本表【只存证件号的后 4 位】加星号，完整号码连数据库都不留。
    2. 接口层面【拒绝真实身份证格式】的输入（见 app/schemas/profile.py）。
    3. 状态只有「未实名 / 已实名」两种，够课程演示用。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# 实名状态的两个取值，写成常量防止打错字
VERIFY_UNVERIFIED = "unverified"  # 未实名
VERIFY_VERIFIED = "verified"  # 已实名

VERIFY_LABELS = {
    VERIFY_UNVERIFIED: "未实名",
    VERIFY_VERIFIED: "已实名",
}


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 一个用户只能有一条资料，所以这里加 unique
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    # 昵称，可空（不填就用用户名当显示名）
    nickname: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # 头像的访问路径，形如 /static/a1b2c3.png
    # 只存路径，不存图片本身。图片实际躺在 uploads/ 目录里
    avatar_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # 模拟手机号，可空；加 unique 是为了演示「一个手机号只能绑一个账号」
    phone: Mapped[str | None] = mapped_column(
        String(20), unique=True, index=True, nullable=True
    )

    # ↓↓↓ 以下是模拟实名信息 ↓↓↓

    # 模拟姓名（测试用姓名，比如「张三」）
    real_name: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # 证件号掩码，形如 ****1234。完整号码从不入库
    id_card_masked: Mapped[str | None] = mapped_column(String(32), nullable=True)
    identity_file_id: Mapped[int | None] = mapped_column(ForeignKey("identity_files.id", name="fk_profile_identity_file"))

    # 实名状态：unverified / verified
    verify_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=VERIFY_UNVERIFIED,
        server_default=VERIFY_UNVERIFIED,
    )

    # 什么时候完成的模拟实名
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # 最后更新时间，每次改资料数据库自动刷新
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"<UserProfile user_id={self.user_id} "
            f"phone={self.phone!r} verify={self.verify_status!r}>"
        )
