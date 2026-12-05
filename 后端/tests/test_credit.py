"""模拟信用评分的测试。

重点：
1. 第一次查分能自动算出来
2. 资料越完整、越可信，分数越高（规则真的在起作用）
3. 账号注册满 7 天会加分
4. 进了黑名单，分数直接压到 300
5. 保留历史：重算多次就有多条记录
6. 预留函数 recalculate_credit_score() 能单独调用
"""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.roles import ROLE_ADMIN
from app.models.credit_score import CreditScore
from app.models.user import User
from app.services.credit import recalculate_credit_score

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


def _score_of(client, token):
    return client.get("/api/users/me/credit-score", headers=_h(token)).json()


# ---------------- 基础 ----------------


def test_requires_login(client):
    assert client.get("/api/users/me/credit-score").status_code == 401


def test_first_read_calculates_score(client):
    _register(client, "bob")
    token = _login(client, "bob")

    body = _score_of(client, token)
    assert body["user_id"] == 1
    # 什么都没做的新用户：600 基础分
    assert body["score"] == 600
    assert body["level"] == "fair"
    assert body["level_label"] == "一般"
    # 明细里至少要有基础分这一条
    assert body["breakdown"][0]["item"] == "基础分"
    assert body["computed_at"] is not None


def test_breakdown_explains_every_item(client):
    """明细要能解释清楚每一项：加分项、没加上的项都要有。"""
    _register(client, "bob")
    token = _login(client, "bob")

    items = _score_of(client, token)["breakdown"]
    names = [item["item"] for item in items]
    assert "基础分" in names
    assert "完成模拟实名" in names or "模拟实名" in names
    assert any("注册满" in name for name in names)


# ---------------- 规则生效 ----------------


def test_complete_profile_scores_higher(client):
    """填了昵称和手机号的人，比什么都没填的人高 20 分。"""
    bare = _register(client, "bob")
    bare_token = _login(client, "bob")
    bare_score = _score_of(client, bare_token)["score"]

    _register(client, "carol")
    carol_token = _login(client, "carol")
    client.put(
        "/api/users/me/profile",
        json={"nickname": "小卡", "phone": "13800000001"},
        headers=_h(carol_token),
    )
    filled_score = _score_of(client, carol_token)["score"]

    assert filled_score == bare_score + 20  # 昵称 +10，手机号 +10


def test_verified_user_scores_higher(client):
    _register(client, "bob")
    token = _login(client, "bob")
    before = _score_of(client, token)["score"]

    client.post(
        "/api/users/me/verify",
        json={"real_name": "张三", "fake_id_card": "TEST-0001-5678"},
        headers=_h(token),
    )
    after = _score_of(client, token)["score"]

    # 注意：实名之后直接 GET 拿到的还是第一次算出来的旧分（历史记录），
    # 想看到新分数必须主动重算——这正是「保留历史」的表现。
    assert after == before

    recalculated = client.post(
        "/api/users/me/credit-score/recalculate", headers=_h(token)
    ).json()

    assert recalculated["score"] == before + 50


def test_account_age_bonus(client, db):
    """把注册时间改到 10 天前，重算应该多 20 分。"""
    _register(client, "bob")
    token = _login(client, "bob")
    before = _score_of(client, token)["score"]

    bob = db.scalar(select(User).where(User.username == "bob"))
    bob.created_at = datetime.now() - timedelta(days=10)
    db.commit()

    after = client.post("/api/users/me/credit-score/recalculate", headers=_h(token)).json()
    assert after["score"] == before + 20

    age_items = [i for i in after["breakdown"] if "注册满" in i["item"]]
    assert age_items[0]["delta"] == 20


def test_blacklisted_user_drops_to_minimum(client, db):
    """进了黑名单 -> 分数直接压到 300。"""
    _register(client, "alice")
    _register(client, "bob")
    _promote_to_admin(db, "alice")
    admin_token = _login(client, "alice")
    bob_token = _login(client, "bob")

    # 先算一次，拿到正常分数
    normal = _score_of(client, bob_token)["score"]
    assert normal >= 600

    # 拉黑再重算
    client.post(
        "/api/admin/blacklist",
        json={"user_id": 2, "reason": "模拟逾期未还"},
        headers=_h(admin_token),
    )
    after = client.post("/api/users/me/credit-score/recalculate", headers=_h(bob_token)).json()

    assert after["score"] == 300
    assert after["level"] == "poor"
    assert after["level_label"] == "较差"


# ---------------- 历史与预留函数 ----------------


def test_keeps_history(client, db):
    """重算两次，就有两条评分记录（保留历史）。"""
    _register(client, "bob")
    token = _login(client, "bob")

    client.get("/api/users/me/credit-score", headers=_h(token))  # 第一次：自动算
    client.post("/api/users/me/credit-score/recalculate", headers=_h(token))

    rows = db.scalars(select(CreditScore).where(CreditScore.user_id == 1)).all()
    assert len(rows) == 2


def test_recalculate_service_function(client, db):
    """直接调用预留函数，应该存下一条新记录并返回。"""
    _register(client, "bob")

    record = recalculate_credit_score(1, db=db)
    assert record.id > 0
    assert record.score == 600
    assert "基础分" in record.detail
