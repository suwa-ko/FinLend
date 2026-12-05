"""角色权限的测试。

要验证的三件事：
1. 借款人访问管理端 -> 403（知道你是谁，但你没权限）
2. 没登录访问管理端 -> 401（根本没证明你是谁）
3. 管理员访问管理端 -> 200
"""

from sqlalchemy import select

from app.core.roles import ROLE_ADMIN
from app.models.user import User

PASSWORD = "123456"


def _register(client, username="alice"):
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, username="alice"):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _promote_to_admin(db, username="alice"):
    """直接改数据库把这个人设成管理员（相当于跑了 scripts/make_admin）。"""
    user = db.scalar(select(User).where(User.username == username))
    user.role = ROLE_ADMIN
    db.commit()


def _auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_borrower_cannot_access_admin_api(client):
    """普通借款人调管理端接口 -> 403。"""
    _register(client)
    token = _login(client)

    response = client.get("/api/admin/ping", headers=_auth_header(token))
    assert response.status_code == 403
    assert "管理员" in response.json()["detail"]


def test_anonymous_cannot_access_admin_api(client):
    """不登录直接调管理端接口 -> 401（不是 403，因为连身份都没证明）。"""
    response = client.get("/api/admin/ping")
    assert response.status_code == 401


def test_admin_can_access_admin_api(client, db):
    """管理员能调通，返回里带着自己的用户名和角色。"""
    _register(client)
    _promote_to_admin(db, "alice")
    token = _login(client)

    response = client.get("/api/admin/ping", headers=_auth_header(token))
    assert response.status_code == 200

    body = response.json()
    assert body["user_id"] == 1
    assert body["role"] == ROLE_ADMIN
    assert "alice" in body["message"]


def test_promotion_takes_effect_without_relogin(client, db):
    """先登录拿票，再被提升为管理员 —— 不用重新登录就立刻有权限。

    为什么能这样？因为 require_admin 判断的是「数据库里当前的角色」，
    不是令牌里那份签发时的角色快照。
    这是有意设计的：权限变更要实时生效，不用等用户重新登录。
    """
    _register(client)
    token = _login(client)  # 此时令牌里写的还是 borrower

    # 先确认现在进不去
    assert client.get("/api/admin/ping", headers=_auth_header(token)).status_code == 403

    # 提升为管理员
    _promote_to_admin(db, "alice")

    # 还是同一张令牌，但现在能进了
    assert client.get("/api/admin/ping", headers=_auth_header(token)).status_code == 200
