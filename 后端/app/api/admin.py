"""管理端接口（只有管理员能访问）。

这个文件先放一个连通性检查，用来证明「角色权限」真的生效了。

后面做贷款产品管理、黑名单管理时，管理端接口都写在这个文件里，
每个接口的参数里都带 current_user: User = Depends(require_admin)，
就自动变成「管理员专用」。
"""

from fastapi import APIRouter, Depends

from app.api.deps import require_admin
from app.models.user import User

router = APIRouter(prefix="/api/admin", tags=["管理端"])


@router.get(
    "/ping",
    summary="管理员专用：连通性检查",
    responses={403: {"description": "当前账号不是管理员"}},
)
def admin_ping(current_user: User = Depends(require_admin)):
    """只有 admin 能调通这个接口。

    借款人调它会被 403 挡住；没登录的人调它会被 401 挡住。
    这两个区别很重要：
    - 401 = 你没证明你是谁
    - 403 = 知道你是谁，但你没这个权限
    """
    return {
        "message": f"你好，管理员 {current_user.username}",
        "user_id": current_user.id,
        "role": current_user.role,
    }
