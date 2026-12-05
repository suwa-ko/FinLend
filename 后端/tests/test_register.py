"""注册接口的测试。

这些测试用的是 conftest.py 里那个 client（内存数据库），
所以每个测试都可以放心用同样的用户名，互不干扰，也不会弄脏 loan.db。
"""

from sqlalchemy import select

from app.core.security import verify_password
from app.models.user import User


def test_register_success(client):
    """正常注册：返回 201，并且返回的信息里不该有密码。"""
    response = client.post(
        "/api/auth/register",
        json={"username": "alice", "password": "123456"},
    )
    assert response.status_code == 201

    body = response.json()
    assert body["username"] == "alice"
    assert body["role"] == "borrower"
    assert body["is_active"] is True
    assert body["id"] > 0
    assert "created_at" in body
    # 最重要的两条：密码绝不能出现在返回里
    assert "password" not in body
    assert "password_hash" not in body


def test_register_duplicate_username(client):
    """同一个用户名注册两次：第二次返回 409（冲突），不是 500（服务器崩了）。"""
    payload = {"username": "bob", "password": "123456"}
    assert client.post("/api/auth/register", json=payload).status_code == 201

    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 409
    assert "已经" in response.json()["detail"]


def test_register_username_too_short(client):
    """用户名 2 位：格式校验不通过，返回 422。"""
    response = client.post(
        "/api/auth/register",
        json={"username": "ab", "password": "123456"},
    )
    assert response.status_code == 422


def test_register_username_bad_chars(client):
    """用户名带中文/空格：只允许字母数字下划线，返回 422。"""
    response = client.post(
        "/api/auth/register",
        json={"username": "张三", "password": "123456"},
    )
    assert response.status_code == 422


def test_register_password_too_short(client):
    """密码 3 位：太短，返回 422。"""
    response = client.post(
        "/api/auth/register",
        json={"username": "carol", "password": "123"},
    )
    assert response.status_code == 422


def test_password_is_hashed_in_database(client, db):
    """核心安全测试：库里存的必须是哈希，不是明文，而且能校验回来。"""
    client.post(
        "/api/auth/register",
        json={"username": "dave", "password": "mypassword"},
    )

    user = db.scalar(select(User).where(User.username == "dave"))
    assert user is not None
    # 存的不是明文
    assert user.password_hash != "mypassword"
    # bcrypt 的哈希都以 $2 开头
    assert user.password_hash.startswith("$2")
    # 用正确密码能校验通过（说明第 3 步登录可以靠它判断）
    assert verify_password("mypassword", user.password_hash) is True
    # 用错误密码校验不通过
    assert verify_password("wrongpassword", user.password_hash) is False
