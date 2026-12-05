"""会话续期 + 退出的测试。

覆盖的关键行为：
- 登录发两把票（短票 + 长票）
- 用长票能换一套新票，换完旧长票立刻作废（轮换）
- 新短票能用，旧长票不能再用
- 长票不能当短票用，短票也不能当长票用（type 标记的作用）
- 退出登录后，长票不能再用
- 退出可以重复调用（幂等），不报错
"""

from app.core.security import create_refresh_token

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
    return response.json()


def _refresh(client, refresh_token):
    return client.post("/api/auth/refresh", json={"refresh_token": refresh_token})


def _logout(client, refresh_token):
    return client.post("/api/auth/logout", json={"refresh_token": refresh_token})


def _auth_header(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------- 登录发的票 ----------------


def test_login_returns_two_tokens(client):
    _register(client)
    body = _login(client)

    assert body["access_token"].count(".") == 2
    assert body["refresh_token"].count(".") == 2
    assert body["access_token"] != body["refresh_token"]
    assert body["expires_in"] == 120 * 60
    assert body["refresh_expires_in"] == 7 * 24 * 60 * 60


# ---------------- 续期 ----------------


def test_refresh_returns_new_pair(client):
    _register(client)
    old = _login(client)

    response = _refresh(client, old["refresh_token"])
    assert response.status_code == 200

    new = response.json()

    # 长票必须是新的：每次签发都带一个随机编号 jti，所以两串一定不同
    assert new["refresh_token"] != old["refresh_token"]

    # 注意这里【不】断言「新短票 != 旧短票」，原因：
    # 短票（access token）的内容只有 用户id + 角色 + 类型 + 签发时间 + 过期时间，
    # 而时间只精确到秒。如果在同一秒内连续签发两次，内容完全一样、签名也一样，
    # 两串字符串会一字不差 —— 这是 JWT 的正常行为，不是 bug。
    # 所以这里只要求它是一张格式正确的票，能不能用由下一个测试去验证。
    assert new["access_token"].count(".") == 2

    assert new["user"]["username"] == "alice"


def test_old_refresh_token_is_rotated_out(client):
    """用完一次的长票，第二次就不好使了。"""
    _register(client)
    old = _login(client)

    assert _refresh(client, old["refresh_token"]).status_code == 200

    # 再用同一张旧长票
    response = _refresh(client, old["refresh_token"])
    assert response.status_code == 401
    assert "失效" in response.json()["detail"]


def test_new_access_token_works(client):
    """换出来的新短票真的能访问受保护接口。"""
    _register(client)
    old = _login(client)
    new = _refresh(client, old["refresh_token"]).json()

    response = client.get("/api/auth/me", headers=_auth_header(new["access_token"]))
    assert response.status_code == 200
    assert response.json()["username"] == "alice"


def test_refresh_with_garbage_token(client):
    assert _refresh(client, "not-a-real-token").status_code == 401


def test_expired_refresh_token_rejected(client):
    """过期的长票不能续期（直接造一张过期的）。"""
    user = _register(client)
    expired = create_refresh_token(user_id=user["id"], expires_days=-1)

    response = _refresh(client, expired.token)
    assert response.status_code == 401


# ---------------- 两种票不能混用 ----------------


def test_access_token_cannot_be_used_to_refresh(client):
    """拿短票去续期 -> 401。因为短票的 type 是 access，不是 refresh。"""
    _register(client)
    tokens = _login(client)

    response = _refresh(client, tokens["access_token"])
    assert response.status_code == 401


def test_refresh_token_cannot_access_protected_api(client):
    """拿长票去访问受保护接口 -> 401。

    这个测试很重要：如果没有 type 标记，一张 7 天有效的长票就能直接当短票用，
    「短票 2 小时过期」这个安全设计就形同虚设。
    """
    _register(client)
    tokens = _login(client)

    response = client.get("/api/auth/me", headers=_auth_header(tokens["refresh_token"]))
    assert response.status_code == 401


# ---------------- 退出 ----------------


def test_logout_revokes_refresh_token(client):
    _register(client)
    tokens = _login(client)

    assert _logout(client, tokens["refresh_token"]).status_code == 200

    # 退出之后，这张长票不能再续期
    assert _refresh(client, tokens["refresh_token"]).status_code == 401


def test_logout_is_idempotent(client):
    """退出可以重复调用，不报错（前端重试、用户手抖点两次都不会出问题）。"""
    _register(client)
    tokens = _login(client)

    assert _logout(client, tokens["refresh_token"]).status_code == 200
    assert _logout(client, tokens["refresh_token"]).status_code == 200

    # 就算是乱写的令牌，退出也返回成功（目标已经达成了）
    assert _logout(client, "totally-fake").status_code == 200
