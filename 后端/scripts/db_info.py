"""看一眼数据库现在长什么样。

用法（在项目目录下）：

    python -m scripts.db_info             # 列出所有表、每张表几行、当前迁移版本
    python -m scripts.db_info users       # 顺便看 users 表的前 10 行数据
    python -m scripts.db_info user_profiles

为什么要有这个工具：
    以前为了看数据库，要写很长的 python -c "..."，里面的引号一被 PowerShell 吃掉就报语法错误，
    很难受。把它写成文件，就再也不用跟引号打架了。
"""

import sqlite3
import sys

from app.core.config import BASE_DIR

DB_PATH = BASE_DIR / "loan.db"


def main() -> int:
    if not DB_PATH.exists():
        print(f"数据库文件还不存在：{DB_PATH}")
        print("先跑 alembic upgrade head 把表建出来。")
        return 1

    print(f"数据库文件：{DB_PATH}")
    con = sqlite3.connect(DB_PATH)

    # ---------- 1) 所有表 + 每张表多少行 ----------
    print("")
    print("表清单：")
    tables = [
        r[0]
        for r in con.execute(
            "select name from sqlite_master where type='table' order by name"
        )
    ]
    if not tables:
        print("  （一张表都没有）")
    for name in tables:
        count = con.execute(f"select count(*) from {name}").fetchone()[0]
        print(f"  {name:<22} {count} 行")

    # ---------- 2) 当前迁移版本 ----------
    print("")
    print("当前迁移版本：", end="")
    try:
        rows = list(con.execute("select version_num from alembic_version"))
        print(rows[0][0] if rows else "（空，还没执行过任何迁移）")
    except sqlite3.OperationalError:
        print("（没有 alembic_version 表，说明还没跑过迁移）")

    # ---------- 3) 可选：看某张表的数据 ----------
    if len(sys.argv) > 1:
        table = sys.argv[1]
        if table not in tables:
            print("")
            print(f"没有这张表：{table}")
            con.close()
            return 1

        cursor = con.execute(f"select * from {table} limit 10")
        headers = [d[0] for d in cursor.description]
        print("")
        print(f"{table} 的前 10 行：")
        print("  " + " | ".join(headers))
        for row in cursor.fetchall():
            print("  " + " | ".join(str(value) for value in row))

    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
