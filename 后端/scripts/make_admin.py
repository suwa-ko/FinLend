"""把某个账号提升为管理员。

用法（在项目根目录、虚拟环境已激活的情况下）：

    python -m scripts.make_admin alice

这就是课程演示里的「在后台把某个人设成管理员」。
不用改数据库、不用手动写 SQL，一条命令搞定。
"""

import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.roles import ROLE_ADMIN
from app.models.user import User


def main() -> int:
    if len(sys.argv) != 2:
        print("用法：python -m scripts.make_admin <用户名>")
        print("例如：python -m scripts.make_admin alice")
        return 2

    username = sys.argv[1]

    # with 语句：用完自动关闭数据库会话
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))

        if user is None:
            print(f"找不到用户 {username!r}。请先在 /docs 里注册这个账号，再执行本命令。")
            return 1

        if user.role == ROLE_ADMIN:
            print(f"{username} 已经是管理员了，不用重复操作。")
            return 0

        user.role = ROLE_ADMIN
        db.commit()
        print(f"已把 {username} 提升为管理员。")
        print("现在用这个账号登录，就能访问 /api/admin/ 下的接口了。")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
