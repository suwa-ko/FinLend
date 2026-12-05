"""黑名单的测试。

重点验证「给账务同学预留的那个函数」真的能当开关用：
    is_blacklisted(user_id, db=db)  ->  True / False

注意测试里调用 is_blacklisted 时一定传 db=db（传测试用的那个内存数据库）。
如果传空，函数会去开真实的 loan.db，那就测不到测试里刚拉黑的人了。
"""

from sqlalchemy import select

from app.core.roles import ROLE_ADMIN
from app.models.user import User
from app.services.blacklist import is_blacklisted

PASSWORD = "123456"


def _register(client, username):
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, username):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def _promote_to_admin(db, username):
    user = db.scalar(select(User).where(User.username == username))
    user.role = ROLE_ADMIN
    db.commit()


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _setup(client, db):
    """准备一个管理员 alice 和一个普通用户 bob。"""
    alice = _register(client, "alice")
    bob = _register(client, "bob")
    _promote_to_admin(db, "alice")
    return alice, bob, _login(client, "alice"), _login(client, "bob")


# ---------------- 拉黑 ----------------


def test_admin_can_blacklist_user(client, db):
    _, bob, admin_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )
    assert response.status_code == 201

    body = response.json()
    assert body["user_id"] == bob["id"]
    assert body["username"] == "bob"  # 列表带了用户名，管理端不用再查一次
    assert body["reason"] == "模拟逾期未还"
    assert body["is_active"] is True

    # 关键：账务同学要用的那个函数，现在应该返回 True
    assert is_blacklisted(bob["id"], db=db) is True


def test_blacklist_twice_conflict(client, db):
    _, bob, admin_token, _ = _setup(client, db)
    payload = {"user_id": bob["id"], "reason": "模拟逾期未还"}

    assert (
        client.post(
            "/api/admin/blacklist", json=payload, headers=_h(admin_token)
        ).status_code
        == 201
    )
    # 再拉一次 -> 409，不会插两条记录
    assert (
        client.post(
            "/api/admin/blacklist", json=payload, headers=_h(admin_token)
        ).status_code
        == 409
    )


def test_blacklist_unknown_user(client, db):
    _, _, admin_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/blacklist",
        json={"user_id": 9999, "reason": "随便写的"},
        headers=_h(admin_token),
    )
    assert response.status_code == 404


def test_cannot_blacklist_yourself(client, db):
    alice, _, admin_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/blacklist",
        json={"user_id": alice["id"], "reason": "手滑"},
        headers=_h(admin_token),
    )
    assert response.status_code == 400
    assert "自己" in response.json()["detail"]


def test_borrower_cannot_blacklist(client, db):
    _, bob, _, bob_token = _setup(client, db)

    response = client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "我想拉黑我自己"},
        headers=_h(bob_token),
    )
    assert response.status_code == 403


# ---------------- 本人视角 ----------------


def test_blacklisted_user_sees_status(client, db):
    _, bob, admin_token, bob_token = _setup(client, db)

    # 拉黑前：没被拉黑
    status_before = client.get(
        "/api/users/me/blacklist-status", headers=_h(bob_token)
    ).json()
    assert status_before["is_blacklisted"] is False
    assert status_before["reason"] is None

    client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )

    # 拉黑后：能看到原因
    status_after = client.get(
        "/api/users/me/blacklist-status", headers=_h(bob_token)
    ).json()
    assert status_after["is_blacklisted"] is True
    assert status_after["reason"] == "模拟逾期未还"
    assert status_after["blacklisted_at"] is not None


# ---------------- 解除 ----------------


def test_remove_from_blacklist(client, db):
    _, bob, admin_token, bob_token = _setup(client, db)
    client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )

    response = client.delete(f"/api/admin/blacklist/{bob['id']}", headers=_h(admin_token))
    assert response.status_code == 200
    assert response.json()["is_active"] is False

    # 解除后：函数返回 False，本人状态也变回未被拉黑
    assert is_blacklisted(bob["id"], db=db) is False
    assert (
        client.get("/api/users/me/blacklist-status", headers=_h(bob_token)).json()[
            "is_blacklisted"
        ]
        is False
    )


def test_remove_when_not_blacklisted(client, db):
    _, bob, admin_token, _ = _setup(client, db)

    response = client.delete(f"/api/admin/blacklist/{bob['id']}", headers=_h(admin_token))
    assert response.status_code == 404


# ---------------- 列表 ----------------


def test_list_hides_removed_by_default(client, db):
    _, bob, admin_token, _ = _setup(client, db)
    client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )
    client.delete(f"/api/admin/blacklist/{bob['id']}", headers=_h(admin_token))

    # 默认只看生效中的 -> 空
    assert client.get("/api/admin/blacklist", headers=_h(admin_token)).json() == []

    # 带上 include_removed=true -> 能看到那条历史记录
    history = client.get(
        "/api/admin/blacklist?include_removed=true", headers=_h(admin_token)
    ).json()
    assert len(history) == 1
    assert history[0]["is_active"] is False
    assert history[0]["username"] == "bob"
