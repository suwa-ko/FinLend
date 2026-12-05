"""用户表。

大白话：这就是「注册用户」这张表长什么样，一行代表一个人。
密码那一列存的是哈希值（password_hash），不是明文。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class User(Base):
    __tablename__ = "users"

    # 自增主键，数据库自己编号 1、2、3……
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 用户名：不许重复（unique=True），并且建索引（index=True）方便按用户名查人
    username: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, nullable=False
    )

    # bcrypt 哈希固定 60 个字符，留 100 位足够
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)

    # 角色：borrower = 借款人（普通用户），admin = 管理员
    # 第 5 步做「角色权限」时会用到这一列，现在先建好，省得以后改表
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, default="borrower", server_default="borrower"
    )

    # 账号是否启用。以后要「禁用账号」就把它改成 False，不用删数据
    # server_default=text("1") 的意思是：数据库层面默认填 1（真），
    # 这样以后给已有数据加这一列时，老数据也不会因为「不能为空」而报错
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )
    credit_line: Mapped[Decimal] = mapped_column(Numeric(18, 2), server_default=text("50000.00"))

    # 注册时间，由数据库自动填当前时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        # 打印对象时看得懂，比如 <User id=1 username='alice' role='borrower'>
        return f"<User id={self.id} username={self.username!r} role={self.role!r}>"
