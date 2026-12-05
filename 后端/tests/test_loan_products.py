"""贷款产品的测试。

重点：
1. 权限：管理端只有 admin 能进（401 / 403）
2. 可见性：借款人只看得到上架的产品，下架的看不到
3. 软删除：下架之后数据库里的行还在，只是 is_active 变 False
4. 单位：金额是分、利率是基点，而且要拒绝小数（金融数据不能用浮点）
"""

from sqlalchemy import select

from app.core.roles import ROLE_ADMIN
from app.models.loan_product import LoanProduct
from app.models.user import User

PASSWORD = "123456"

# 一个「标准产品」的建库参数：1200 基点 = 12%，100~5000 元，90 天
BASE_PAYLOAD = {
    "name": "校园小额贷",
    "annual_rate_bp": 1200,
    "min_amount_cents": 10000,
    "max_amount_cents": 500000,
    "term_days": 90,
    "description": "面向在校学生的测试产品，纯演示用",
}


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
    user = db.scalar(select(User).where(User.username == username))
    user.role = ROLE_ADMIN
    db.commit()


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _create(client, token, **overrides):
    payload = dict(BASE_PAYLOAD)
    payload.update(overrides)
    return client.post("/api/admin/loan-products", json=payload, headers=_h(token))


# ---------------- 权限 ----------------


def test_admin_can_create_product(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)

    response = _create(client, token)
    assert response.status_code == 201

    body = response.json()
    assert body["id"] > 0
    assert body["name"] == "校园小额贷"
    assert body["annual_rate_bp"] == 1200
    assert body["is_active"] is True


def test_borrower_cannot_create_product(client):
    """普通借款人想建产品 -> 403。"""
    _register(client)
    token = _login(client)

    response = _create(client, token)
    assert response.status_code == 403


def test_anonymous_cannot_create_product(client):
    """没登录 -> 401。"""
    response = client.post("/api/admin/loan-products", json=BASE_PAYLOAD)
    assert response.status_code == 401


# ---------------- 借款人端：只能看到上架的 ----------------


def test_public_list_does_not_need_login(client, db):
    """产品列表是公开的，不带令牌也能看。"""
    _register(client)
    _promote_to_admin(db)
    token = _login(client)
    _create(client, token)

    response = client.get("/api/loan-products")  # 没有 headers
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_borrower_only_sees_active_products(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)

    keep = _create(client, token, name="在售产品").json()
    gone = _create(client, token, name="下架产品").json()

    # 下架第二个
    assert (
        client.delete(f"/api/admin/loan-products/{gone['id']}", headers=_h(token)).status_code
        == 200
    )

    # 借款人看到只剩一个
    visible = client.get("/api/loan-products").json()
    assert [p["id"] for p in visible] == [keep["id"]]

    # 管理员还能看到两个
    all_products = client.get("/api/admin/loan-products", headers=_h(token)).json()
    assert len(all_products) == 2


def test_inactive_product_detail_returns_404_for_borrower(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)

    product = _create(client, token).json()
    client.delete(f"/api/admin/loan-products/{product['id']}", headers=_h(token))

    # 借款人打不开详情
    assert client.get(f"/api/loan-products/{product['id']}").status_code == 404
    # 管理员可以（走管理端接口）
    assert (
        client.get("/api/admin/loan-products", headers=_h(token)).json()[0]["is_active"]
        is False
    )


# ---------------- 修改 ----------------


def test_update_product(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)
    product = _create(client, token).json()

    response = client.put(
        f"/api/admin/loan-products/{product['id']}",
        json={"annual_rate_bp": 999, "name": "降息后的产品"},
        headers=_h(token),
    )
    assert response.status_code == 200

    body = response.json()
    assert body["annual_rate_bp"] == 999
    assert body["name"] == "降息后的产品"
    # 没传的字段保持原样
    assert body["term_days"] == 90


def test_update_amount_range_invalid(client, db):
    """把最大额度改到比最小额度还小 -> 422。"""
    _register(client)
    _promote_to_admin(db)
    token = _login(client)
    product = _create(client, token).json()

    response = client.put(
        f"/api/admin/loan-products/{product['id']}",
        json={"max_amount_cents": 5000},  # 比 min(10000) 小
        headers=_h(token),
    )
    assert response.status_code == 422
    assert "不能小于" in response.json()["detail"]


# ---------------- 参数校验（金融数据要用整数） ----------------


def test_create_rejects_zero_rate(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)
    assert _create(client, token, annual_rate_bp=0).status_code == 422


def test_create_rejects_float_money(client, db):
    """金额传小数 -> 422。

    这条测试是给「不能用浮点存钱」这条铁律兜底的：
    接口层面就只收整数，从源头堵住。
    """
    _register(client)
    _promote_to_admin(db)
    token = _login(client)

    response = _create(client, token, min_amount_cents=100.5)
    assert response.status_code == 422


def test_create_rejects_max_less_than_min(client, db):
    _register(client)
    _promote_to_admin(db)
    token = _login(client)

    response = _create(client, token, min_amount_cents=500000, max_amount_cents=10000)
    assert response.status_code == 422


# ---------------- 软删除 ----------------


def test_delete_is_soft(client, db):
    """下架之后，数据库里的行还在，只是 is_active 变成了 False。"""
    _register(client)
    _promote_to_admin(db)
    token = _login(client)
    product = _create(client, token).json()

    response = client.delete(
        f"/api/admin/loan-products/{product['id']}", headers=_h(token)
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False

    # 直接查数据库确认：行还在
    row = db.scalar(select(LoanProduct).where(LoanProduct.id == product["id"]))
    assert row is not None
    assert row.is_active is False
