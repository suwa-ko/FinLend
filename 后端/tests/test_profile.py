"""用户资料 + 模拟实名的测试。

重点验证两件事：
1. 功能正常：能查、能改、能实名、手机号能查重
2. 安全底线：证件号只留后 4 位；不填真实身份证号时不会把完整号存进库
"""

from sqlalchemy import select

from app.models.user_profile import VERIFY_UNVERIFIED, VERIFY_VERIFIED, UserProfile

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


def _h(token):
    return {"Authorization": f"Bearer {token}"}


# ---------------- 查资料 ----------------


def test_profile_requires_login(client):
    assert client.get("/api/users/me/profile").status_code == 401


def test_get_profile_creates_empty_one(client):
    """第一次查资料，会自动创建一条空的。"""
    _register(client)
    token = _login(client)

    response = client.get("/api/users/me/profile", headers=_h(token))
    assert response.status_code == 200

    body = response.json()
    assert body["user_id"] == 1
    assert body["nickname"] is None
    assert body["phone"] is None
    assert body["verify_status"] == VERIFY_UNVERIFIED
    assert body["id_card_masked"] is None


# ---------------- 改资料 ----------------


def test_update_nickname_and_phone(client):
    _register(client)
    token = _login(client)

    response = client.put(
        "/api/users/me/profile",
        json={"nickname": "小张", "phone": "13800000000"},
        headers=_h(token),
    )
    assert response.status_code == 200

    body = response.json()
    assert body["nickname"] == "小张"
    assert body["phone"] == "13800000000"


def test_update_only_one_field_keeps_the_other(client):
    """只改昵称时，手机号不能被顺手清空（这是 exclude_unset 的作用）。"""
    _register(client)
    token = _login(client)

    client.put(
        "/api/users/me/profile",
        json={"nickname": "小张", "phone": "13800000000"},
        headers=_h(token),
    )
    response = client.put(
        "/api/users/me/profile",
        json={"nickname": "老张"},
        headers=_h(token),
    )
    assert response.status_code == 200
    assert response.json()["phone"] == "13800000000"
    assert response.json()["nickname"] == "老张"


def test_invalid_phone_rejected(client):
    """手机号格式不对（10 位 / 不是 1 开头）-> 422。"""
    _register(client)
    token = _login(client)

    assert (
        client.put(
            "/api/users/me/profile", json={"phone": "12345"}, headers=_h(token)
        ).status_code
        == 422
    )


def test_phone_must_be_unique(client):
    """同一个手机号不能绑到两个账号上 -> 409。"""
    _register(client, "alice")
    alice_token = _login(client, "alice")
    client.put(
        "/api/users/me/profile",
        json={"phone": "13800000000"},
        headers=_h(alice_token),
    )

    _register(client, "bob")
    bob_token = _login(client, "bob")
    response = client.put(
        "/api/users/me/profile",
        json={"phone": "13800000000"},
        headers=_h(bob_token),
    )
    assert response.status_code == 409
    assert "已经被" in response.json()["detail"]


# ---------------- 模拟实名 ----------------


def test_verify_success(client):
    _register(client)
    token = _login(client)

    response = client.post(
        "/api/users/me/verify",
        json={"real_name": "张三", "fake_id_card": "TEST-0001-5678"},
        headers=_h(token),
    )
    assert response.status_code == 200

    body = response.json()
    assert body["real_name"] == "张三"
    assert body["id_card_masked"] == "****5678"
    assert body["verify_status"] == VERIFY_VERIFIED
    assert body["verified_at"] is not None


def test_verify_stores_only_masked_id(client, db):
    """核心安全测试：数据库里绝不能有完整的测试证件号。"""
    _register(client)
    token = _login(client)

    client.post(
        "/api/users/me/verify",
        json={"real_name": "张三", "fake_id_card": "TEST-0001-5678"},
        headers=_h(token),
    )

    profile = db.scalar(select(UserProfile))
    assert profile.id_card_masked == "****5678"
    # 完整号码的任何一段都不该出现
    assert "TEST-0001" not in (profile.id_card_masked or "")


def test_verify_rejects_real_id_card_format(client):
    """填真实身份证格式（18 位）会被拒绝 -> 422。这是项目的安全底线。"""
    _register(client)
    token = _login(client)

    response = client.post(
        "/api/users/me/verify",
        json={"real_name": "张三", "fake_id_card": "110101199001011234"},
        headers=_h(token),
    )
    assert response.status_code == 422


def test_verify_twice_conflict(client):
    """已经实名过，再提交 -> 409。"""
    _register(client)
    token = _login(client)
    payload = {"real_name": "张三", "fake_id_card": "TEST-0001-5678"}

    assert (
        client.post("/api/users/me/verify", json=payload, headers=_h(token)).status_code
        == 200
    )
    assert (
        client.post("/api/users/me/verify", json=payload, headers=_h(token)).status_code
        == 409
    )
