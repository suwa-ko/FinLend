"""手动试一下给账务同学预留的那个函数。

用法（在项目目录下）：

    python -m scripts.try_blacklist alice

它会告诉你这个人在不在黑名单里，同时把「账务模块里该怎么写」打印出来。

注意这个脚本里最关键的一行是：
    from app.services.blacklist import is_blacklisted
这句话就是另一个同学需要做全部事情——他不用知道黑名单表怎么设计。
"""

import sys

from app.core.database import SessionLocal
from app.services.blacklist import find_user_by_username, is_blacklisted


def main() -> int:
    if len(sys.argv) != 2:
        print("用法：python -m scripts.try_blacklist <用户名>")
        print("例如：python -m scripts.try_blacklist bob")
        return 2

    username = sys.argv[1]

    with SessionLocal() as db:
        user = find_user_by_username(db, username)
        if user is None:
            print(f"找不到用户 {username!r}，先去注册一个。")
            return 1

        # 账务模块里就是这么判断的
        result = is_blacklisted(user.id)

        print(f"用户 {username}（id={user.id}）")
        print(f"是否在黑名单里：{result}")
        print("")
        print("账务模块里的写法就是这三行：")
        print("    from app.services.blacklist import is_blacklisted")
        print("")
        print("    if is_blacklisted(user.id):")
        print('        raise HTTPException(status_code=403, detail="你在黑名单里，暂时不能借款")')

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
