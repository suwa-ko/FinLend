"""角色常量。

大白话：项目里「角色」只有这几个值，写成常量是为了防止手写字符串打错字。
如果没有常量，代码里到处是手写的 "admin"、"admni"，
拼错了 Python 不会报错，接口就会莫名其妙地不让人进——这种 bug 最难查。
"""

ROLE_BORROWER = "borrower"  # 借款人（普通用户，注册默认就是这个）
ROLE_ADMIN = "admin"  # 管理员（能进管理端）

# 中文名，返回给前端显示用
ROLE_LABELS = {
    ROLE_BORROWER: "借款人",
    ROLE_ADMIN: "管理员",
}

# 所有的合法角色，以后校验用
ALL_ROLES = (ROLE_BORROWER, ROLE_ADMIN)
