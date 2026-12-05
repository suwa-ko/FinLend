"""站内消息的测试。

重点：
1. 给账务同学预留的 create_message() 真的能发出去、能查到
2. 收件人只看得到自己的消息（防越权）
3. 标记已读、未读数变化
4. 拉黑某人时，会自动给他发一条消息（两个预留函数的协作）
"""

from sqlalchemy import select

from app.core.roles import ROLE_ADMIN
from app.models.message import Message
from app.models.user import User
from app.services.message import MESSAGE_APPROVAL, MESSAGE_SYSTEM, create_message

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
    alice = _register(client, "alice")  # 管理员
    bob = _register(client, "bob")  # 普通用户
    carol = _register(client, "carol")  # 普通用户
    _promote_to_admin(db, "alice")
    return alice, bob, carol, _login(client, "alice"), _login(client, "bob"), _login(
        client, "carol"
    )


# ---------------- 预留函数本身 ----------------


def test_create_message_function(client, db):
    """直接调用 create_message()，消息应该落到数据库里。"""
    _register(client, "bob")
    bob = db.scalar(select(User).where(User.username == "bob"))

    message = create_message(
        bob.id,
        MESSAGE_APPROVAL,
        "借款申请已通过",
        "你的申请 #1 已通过审核，请尽快签约。",
        db=db,
    )

    assert message.id > 0
    assert message.is_read is False
    assert message.read_at is None
    assert message.type == MESSAGE_APPROVAL

    # 数据库里真的有一条
    count = db.scalar(select(Message).where(Message.user_id == bob.id))
    assert count is not None


def test_rolling_back_shared_session_discards_message_and_caller_changes(client, db):
    bob = _register(client, "bob")
    user = db.get(User, bob["id"])
    user.is_active = False
    create_message(user.id, MESSAGE_SYSTEM, "变更通知", "测试回滚", db=db)

    db.rollback()

    assert db.get(User, bob["id"]).is_active is True
    assert db.scalar(select(Message).where(Message.user_id == bob["id"])) is None


def test_blacklisting_sends_message(client, db):
    """拉黑某人时，会自动给他发一条消息说明原因（两个预留函数的协作）。"""
    _, bob, _, admin_token, bob_token, _ = _setup(client, db)

    client.post(
        "/api/admin/blacklist",
        json={"user_id": bob["id"], "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )

    messages = client.get("/api/messages", headers=_h(bob_token)).json()
    assert len(messages) == 1
    assert messages[0]["type"] == MESSAGE_SYSTEM
    assert "黑名单" in messages[0]["title"]
    assert "模拟逾期未还" in messages[0]["content"]


# ---------------- 收发 ----------------


def test_admin_sends_and_user_receives(client, db):
    _, bob, _, admin_token, bob_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/messages",
        json={
            "user_id": bob["id"],
            "type": MESSAGE_SYSTEM,
            "title": "系统通知",
            "content": "平台将于今晚维护",
        },
        headers=_h(admin_token),
    )
    assert response.status_code == 201
    assert response.json()["user_id"] == bob["id"]

    messages = client.get("/api/messages", headers=_h(bob_token)).json()
    assert len(messages) == 1
    assert messages[0]["title"] == "系统通知"
    assert messages[0]["is_read"] is False


def test_user_only_sees_own_messages(client, db):
    """bob 和 carol 各一条消息，bob 只能看到自己的。"""
    _, bob, carol, admin_token, bob_token, carol_token = _setup(client, db)

    for target, title in ((bob, "给 bob 的"), (carol, "给 carol 的")):
        client.post(
            "/api/admin/messages",
            json={
                "user_id": target["id"],
                "type": MESSAGE_SYSTEM,
                "title": title,
                "content": "内容",
            },
            headers=_h(admin_token),
        )

    bob_messages = client.get("/api/messages", headers=_h(bob_token)).json()
    assert len(bob_messages) == 1
    assert bob_messages[0]["title"] == "给 bob 的"

    carol_messages = client.get("/api/messages", headers=_h(carol_token)).json()
    assert len(carol_messages) == 1
    assert carol_messages[0]["title"] == "给 carol 的"


def test_borrower_cannot_send_message(client, db):
    _, bob, _, _, bob_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/messages",
        json={"user_id": bob["id"], "type": "system", "title": "自己发给自己", "content": "x"},
        headers=_h(bob_token),
    )
    assert response.status_code == 403


def test_send_to_unknown_user(client, db):
    _, _, _, admin_token, _, _ = _setup(client, db)

    response = client.post(
        "/api/admin/messages",
        json={"user_id": 9999, "type": "system", "title": "x", "content": "y"},
        headers=_h(admin_token),
    )
    assert response.status_code == 404


# ---------------- 已读 / 未读数 ----------------


def test_mark_as_read_and_unread_count(client, db):
    _, bob, _, admin_token, bob_token, _ = _setup(client, db)

    for title in ("第一条", "第二条"):
        client.post(
            "/api/admin/messages",
            json={
                "user_id": bob["id"],
                "type": MESSAGE_SYSTEM,
                "title": title,
                "content": "内容",
            },
            headers=_h(admin_token),
        )

    # 一开始两条都未读
    assert client.get("/api/messages/unread-count", headers=_h(bob_token)).json() == {
        "unread": 2
    }

    # 标记第一条已读（列表按 id 倒序，取最后一条即最早那条）
    messages = client.get("/api/messages", headers=_h(bob_token)).json()
    first_id = messages[-1]["id"]
    response = client.post(f"/api/messages/{first_id}/read", headers=_h(bob_token))
    assert response.status_code == 200
    assert response.json()["is_read"] is True
    assert response.json()["read_at"] is not None

    # 未读数变成 1
    assert client.get("/api/messages/unread-count", headers=_h(bob_token)).json() == {
        "unread": 1
    }

    # 重复标记已读不报错（幂等）
    assert (
        client.post(f"/api/messages/{first_id}/read", headers=_h(bob_token)).status_code
        == 200
    )


def test_only_unread_filter(client, db):
    _, bob, _, admin_token, bob_token, _ = _setup(client, db)

    for title in ("第一条", "第二条"):
        client.post(
            "/api/admin/messages",
            json={
                "user_id": bob["id"],
                "type": MESSAGE_SYSTEM,
                "title": title,
                "content": "内容",
            },
            headers=_h(admin_token),
        )

    newest_id = client.get("/api/messages", headers=_h(bob_token)).json()[0]["id"]
    client.post(f"/api/messages/{newest_id}/read", headers=_h(bob_token))

    unread = client.get("/api/messages?only_unread=true", headers=_h(bob_token)).json()
    assert len(unread) == 1
    assert unread[0]["title"] == "第一条"


def test_cannot_read_someone_elses_message(client, db):
    """bob 拿着 carol 的消息 id 去标记已读 -> 404（不是 403，避免泄露存在性）。"""
    _, _, carol, admin_token, bob_token, _ = _setup(client, db)

    message = client.post(
        "/api/admin/messages",
        json={
            "user_id": carol["id"],
            "type": MESSAGE_SYSTEM,
            "title": "给 carol 的",
            "content": "内容",
        },
        headers=_h(admin_token),
    ).json()

    response = client.post(f"/api/messages/{message['id']}/read", headers=_h(bob_token))
    assert response.status_code == 404


# ---------------- 群发 ----------------


def test_broadcast_to_all_active_users(client, db):
    _, bob, _, admin_token, bob_token, _ = _setup(client, db)

    response = client.post(
        "/api/admin/messages/broadcast",
        json={"type": MESSAGE_SYSTEM, "title": "平台公告", "content": "周末系统维护"},
        headers=_h(admin_token),
    )
    assert response.status_code == 200
    # alice + bob + carol 三个正常账号
    assert response.json()["sent"] == 3

    bob_messages = client.get("/api/messages", headers=_h(bob_token)).json()
    assert any(m["title"] == "平台公告" for m in bob_messages)
