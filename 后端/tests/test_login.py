"""登录 + 令牌的测试。

覆盖的情况：
- 密码对 -> 拿到令牌
- 密码错 / 用户不存在 -> 401
- 没带令牌 / 令牌是假的 / 令牌过期 -> 401
- 账号被禁用 -> 403
"""

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.user import User

PASSWORD = "123456"


def _register(client, username="alice", password=PASSWORD):
    """注册一个账号，顺便把返回的用户信息带出来（里面有 id）。"""
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, username="alice", password=PASSWORD):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )


def _auth_header(token: str) -> dict:
    """前端带令牌的固定写法：Authorization: Bearer <令牌>"""
    return {"Authorization": f"Bearer {token}"}


# ---------------- 登录 ----------------


def test_login_success(client):
    _register(client)
    response = _login(client)
    assert response.status_code == 200

    body = response.json()
    assert body["token_type"] == "bearer"
    # JWT 是「三段用点连起来」的字符串，所以必然有两个点
    assert body["access_token"].count(".") == 2
    assert body["expires_in"] > 0
    assert body["user"]["username"] == "alice"
    # 返回里依然不能有密码
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]


def test_login_wrong_password(client):
    _register(client)
    response = _login(client, password="wrong-password")
    assert response.status_code == 401
    assert "不对" in response.json()["detail"]


def test_login_unknown_user(client):
    """用户根本不存在，也返回 401，而且提示跟密码错时一模一样（避免泄露哪些用户名存在）。"""
    response = _login(client, username="nobody")
    assert response.status_code == 401
    assert response.json()["detail"] == "用户名或密码不对"


def test_login_short_password_returns_401_not_422(client):
    """登录时填 3 位密码，应该按「密码错」处理返回 401，而不是参数格式错返回 422。"""
    _register(client)
    assert _login(client, password="123").status_code == 401


# ---------------- 验票（/me） ----------------


def test_me_without_token(client):
    """不带令牌访问受保护接口，返回 401。"""
    response = client.get("/api/auth/me")
    assert response.status_code == 401


def test_me_with_token(client):
    """带上登录拿到的令牌，能查到自己的信息。"""
    _register(client)
    token = _login(client).json()["access_token"]

    response = client.get("/api/auth/me", headers=_auth_header(token))
    assert response.status_code == 200
    assert response.json()["username"] == "alice"
    assert response.json()["role"] == "borrower"


def test_me_with_garbage_token(client):
    """随便编一串垃圾当令牌，返回 401。"""
    response = client.get("/api/auth/me", headers=_auth_header("not-a-real-token"))
    assert response.status_code == 401


def test_expired_token_rejected(client):
    """过期的令牌不能用。直接用 create_access_token 造一张过期的票。"""
    user = _register(client)  # 用注册返回的 id，省得再查一次数据库
    expired_token = create_access_token(
        user_id=user["id"],
        role=user["role"],
        expires_minutes=-1,  # 负数 = 签发时就已经过期了
    )

    response = client.get("/api/auth/me", headers=_auth_header(expired_token))
    assert response.status_code == 401


# ---------------- 禁用账号 ----------------


def test_disabled_account_cannot_login(client, db):
    """账号被禁用后：令牌也没用了，登录也会被拒（403）。"""
    _register(client)

    # 直接改数据库，把账号禁掉（相当于管理员在后台点了「禁用」）
    user = db.scalar(select(User).where(User.username == "alice"))
    user.is_active = False
    db.commit()

    assert _login(client).status_code == 403
