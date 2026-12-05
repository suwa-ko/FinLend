"""修改密码的测试。

要验证的：
1. 旧密码正确 -> 改成功，新密码能登录、旧密码不能登录
2. 旧密码错误 -> 400
3. 新密码太短 -> 422
4. 新密码和旧密码一样 -> 400
5. 改完密码后，之前签发的长票（refresh_token）全部失效
6. 没登录不能改
"""

from sqlalchemy import select

from app.models.user import User

PASSWORD = "123456"
NEW_PASSWORD = "newpass888"


def _register(client, username="alice", password=PASSWORD):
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


def _change(client, token, old_password, new_password):
    return client.put(
        "/api/users/me/password",
        json={"old_password": old_password, "new_password": new_password},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_change_password_success(client):
    """改成功后：新密码能登录，旧密码登不上。"""
    _register(client)
    token = _login(client).json()["access_token"]

    response = _change(client, token, PASSWORD, NEW_PASSWORD)
    assert response.status_code == 200
    assert "密码已修改" in response.json()["detail"]

    # 新密码可以登录
    assert _login(client, password=NEW_PASSWORD).status_code == 200
    # 旧密码不行了
    assert _login(client, password=PASSWORD).status_code == 401


def test_wrong_old_password_rejected(client):
    _register(client)
    token = _login(client).json()["access_token"]

    response = _change(client, token, "not-my-password", NEW_PASSWORD)
    assert response.status_code == 400
    assert "密码" in response.json()["detail"]

    # 密码没被改掉，原密码还能登录
    assert _login(client).status_code == 200


def test_new_password_too_short(client):
    _register(client)
    token = _login(client).json()["access_token"]

    response = _change(client, token, PASSWORD, "123")
    assert response.status_code == 422


def test_same_password_rejected(client):
    _register(client)
    token = _login(client).json()["access_token"]

    response = _change(client, token, PASSWORD, PASSWORD)
    assert response.status_code == 400
    assert "不能和当前密码一样" in response.json()["detail"]


def test_refresh_tokens_revoked_after_change(client):
    """安全要求：改完密码，之前签发的长票全部作废（其他设备需要重新登录）。"""
    _register(client)
    login_data = _login(client).json()
    token = login_data["access_token"]
    old_refresh = login_data["refresh_token"]

    assert _change(client, token, PASSWORD, NEW_PASSWORD).status_code == 200

    # 用旧长票续期 -> 应该被拒绝
    response = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert response.status_code == 401

    # 重新登录拿到的新长票是好的
    new_login = _login(client, password=NEW_PASSWORD).json()
    assert (
        client.post(
            "/api/auth/refresh", json={"refresh_token": new_login["refresh_token"]}
        ).status_code
        == 200
    )


def test_change_password_requires_login(client):
    response = client.put(
        "/api/users/me/password",
        json={"old_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 401


def test_password_is_hashed_after_change(client, db):
    """改完之后库里存的仍然是哈希，不是明文。"""
    _register(client)
    token = _login(client).json()["access_token"]
    _change(client, token, PASSWORD, NEW_PASSWORD)

    user = db.scalar(select(User).where(User.username == "alice"))
    assert user.password_hash != NEW_PASSWORD
    assert user.password_hash.startswith("$2")
