import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app import main
from app.api import ledger as ledger_api
from app.api.ledger import business_time
from app.core import config
from app.core.database import Base, enable_foreign_keys, get_db
from app.core.roles import ROLE_ADMIN
from app.core.security import hash_password
from app.models import ledger as models
from app.models.loan_product import LoanProduct
from app.models.message import Message
from app.models.user import User
from app.models.user_profile import VERIFY_VERIFIED, UserProfile

BASE = "/api/v1"
REQUEST = {"product_id": 1, "amount": "12000.00", "term": 12}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    db_path = tmp_path / "ledger.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    event.listen(engine, "connect", enable_foreign_keys)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    password = hash_password("test-password")
    with sessions.begin() as db:
        db.add_all([
            User(id=1, username="borrower", password_hash=password),
            User(id=2, username="admin", password_hash=password, role=ROLE_ADMIN),
        ])
        db.flush()
        db.add_all([
            UserProfile(user_id=1, verify_status=VERIFY_VERIFIED),
            models.TAccount(user_id=1, balance=Decimal("5000.00")),
            models.TAccountFlow(user_id=1, type=1, business_no="INIT", amount=Decimal("5000.00"),
                                balance_after=Decimal("5000.00")),
        ])
        for repay_type in (1, 2, 3):
            db.add(LoanProduct(id=repay_type, name=f"Product {repay_type}", repay_type=repay_type,
                               annual_rate_bp=1200, min_amount_cents=100000, max_amount_cents=5000000,
                               min_term=3, term_days=720))

    def test_db():
        with sessions() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, get_db, test_db)
    with TestClient(main.app) as client:
        client.borrower = login(client, "borrower")
        client.admin = login(client, "admin", "/admin/auth/login")
        yield client, sessions, db_path
    engine.dispose()


def login(client, username, route="/auth/login"):
    payload = {"username": username, "password": "test-password"}
    tokens = data(client.post(BASE + route, json=payload))
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def post(client, path, body=None, *, key, actor=None):
    return client.post(BASE + path, json=body, headers={**(actor or client.borrower), "Idempotency-Key": key})


def data(response):
    assert response.is_success and response.json()["code"] == 0, response.text
    return response.json()["data"]


def approve_and_sign(client, request, key):
    app_id = data(post(client, "/applications", request, key=key))["application_id"]
    data(post(client, f"/admin/applications/{app_id}/audit", {"decision": "APPROVE"}, key=key, actor=client.admin))
    data(post(client, f"/applications/{app_id}/sign", {"confirmed": True}, key=key))
    return app_id


def deposit_loan(client, product_id=1):
    app_id = approve_and_sign(client, {**REQUEST, "product_id": product_id}, "apply")
    data(post(client, f"/admin/applications/{app_id}/lend", key="lend", actor=client.admin))
    return app_id


def set_first_due_date(sessions, app_id, days_ago=0):
    with sessions.begin() as session:
        plan = session.scalar(
            select(models.TRepaymentPlan).where(
                models.TRepaymentPlan.application_id == int(app_id),
                models.TRepaymentPlan.period_no == 1,
            )
        )
        plan.due_date = business_time().date() - timedelta(days=days_ago)
        plan.last_penalty_date = plan.due_date


@pytest.mark.parametrize(("product_id", "first_due", "total_interest"), [
    (1, "1066.19", "794.23"),
    (2, "1120.00", "780.00"),
    (3, "120.00", "1440.00"),
])
def test_lend_and_settle(ledger, product_id, first_due, total_interest):
    client, sessions, _ = ledger
    app_id = deposit_loan(client, product_id)
    plans = data(client.get(f"{BASE}/applications/{app_id}/plans", headers=client.borrower))
    assert len(plans) == 12
    assert plans[0]["due_amount"] == first_due
    assert sum(Decimal(row["interest"]) for row in plans) == Decimal(total_interest)
    assert sum(Decimal(row["principal"]) for row in plans) == Decimal("12000.00")
    repay_request = {"plan_id": plans[0]["plan_id"], "confirm_amount": first_due}
    early = post(client, f"/applications/{app_id}/repay", repay_request, key="before-due")
    assert early.status_code == 409 and early.json()["code"] == 40916
    assert data(client.get(f"{BASE}/applications/{app_id}/repayments", headers=client.borrower)) == []

    set_first_due_date(sessions, app_id)
    quote_path = f"{BASE}/applications/{app_id}/settlement-quote"
    old_quote = data(client.get(quote_path, headers=client.borrower))
    mismatch = post(client, f"/applications/{app_id}/repay",
                    {**repay_request, "confirm_amount": "0.01"}, key="wrong-amount")
    assert mismatch.status_code == 409 and mismatch.json()["code"] == 40912
    paid = data(post(client, f"/applications/{app_id}/repay", repay_request, key="first"))
    replay = data(post(client, f"/applications/{app_id}/repay", repay_request, key="first"))
    assert paid == replay
    settle_path = f"/applications/{app_id}/settle"
    stale = post(client, settle_path, {"confirm_amount": old_quote["total_amount"]}, key="stale-quote")
    assert stale.status_code == 409 and stale.json()["code"] == 40915
    assert len(data(client.get(f"{BASE}/applications/{app_id}/repayments", headers=client.borrower))) == 1

    quote = data(client.get(quote_path, headers=client.borrower))
    result = data(post(client, settle_path, {"confirm_amount": quote["total_amount"]}, key="settle"))
    assert result["total_amount"] == quote["total_amount"]
    assert Decimal(quote["waived_interest"]) == Decimal(total_interest) - Decimal(plans[0]["interest"])
    records = data(client.get(f"{BASE}/applications/{app_id}/repayments", headers=client.borrower))
    assert sum(Decimal(item["waived_interest"]) for item in records[1]["items"]) == Decimal(quote["waived_interest"])
    assert data(client.get(f"{BASE}/applications/{app_id}", headers=client.borrower))["status"] == 4


def test_concurrent_repayment_creates_one_order_and_reconciles(ledger):
    client, sessions, _ = ledger
    app_id = deposit_loan(client)
    set_first_due_date(sessions, app_id)
    plan = data(client.get(f"{BASE}/applications/{app_id}/plans", headers=client.borrower))[0]
    request = {"plan_id": plan["plan_id"], "confirm_amount": plan["due_amount"]}
    start = Barrier(2, timeout=5)

    def repay(key):
        start.wait()
        return post(client, f"/applications/{app_id}/repay", request, key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(repay, ("payment-1", "payment-2")))
    assert sorted(result.status_code for result in results) == [200, 409]
    with sessions() as session:
        orders = session.scalars(select(models.TRepaymentOrder)).all()
        assert len(orders) == 1
        assert len(session.scalars(select(models.TRepaymentRecord)).all()) == 1
        flows = session.scalars(select(models.TAccountFlow)).all()
        account = session.scalar(select(models.TAccount))
        assert account.balance == sum(flow.amount for flow in flows) == Decimal("15933.81")


def test_application_replay_in_another_process(ledger):
    client, _, db_path = ledger
    first = data(post(client, "/applications", REQUEST, key="restart-test"))
    code = """
import os
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    response = client.post("/api/v1/applications",
        headers={"Authorization": os.environ["FINLEND_TEST_AUTH"],"Idempotency-Key":"restart-test"},
        json={"product_id":1,"amount":"12000.00","term":12})
    assert response.status_code == 201, response.text
    print(response.json()["data"]["application_id"])
"""
    replay = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(main.__file__).resolve().parent.parent,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
             "FINLEND_TEST_AUTH": client.borrower["Authorization"], "PYTHONHASHSEED": "9352"},
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )
    assert replay.returncode == 0, replay.stdout + replay.stderr
    assert replay.stdout.strip() == first["application_id"]


def test_lending_rechecks_credit_and_request_key(ledger):
    client, _, _ = ledger
    large = {**REQUEST, "amount": "30000.00"}
    first = approve_and_sign(client, large, "first")
    second = approve_and_sign(client, large, "second")
    data(post(client, f"/admin/applications/{first}/lend", key="lend", actor=client.admin))
    conflict = post(client, f"/admin/applications/{second}/lend", key="lend", actor=client.admin)
    assert conflict.status_code == 409 and conflict.json()["code"] == 40901
    insufficient = post(client, f"/admin/applications/{second}/lend", key="second-lend", actor=client.admin)
    assert insufficient.status_code == 409 and insufficient.json()["code"] == 40907


def test_overdue_scan_applies_daily_penalty_once(ledger):
    client, sessions, _ = ledger
    app_id = deposit_loan(client)
    set_first_due_date(sessions, app_id, days_ago=3)
    report_url = BASE + "/admin/overdue"
    report = data(client.get(report_url, headers=client.admin))
    assert report[0]["overdue_days"] == 3 and report[0]["unpaid_penalty"] == "1.41"
    for new_overdue in (1, 0):
        scan = data(client.post(BASE + "/admin/scan-overdue", headers=client.admin))
        assert scan["marked_overdue_plans"] == new_overdue
        assert data(client.get(report_url, headers=client.admin)) == report

    path = f"/applications/{app_id}"
    first, second, *_ = data(client.get(BASE + path + "/plans", headers=client.borrower))
    skipped = post(client, path + "/repay", {"plan_id": second["plan_id"], "confirm_amount": second["due_amount"]},
                   key="skip-first")
    assert skipped.status_code == 409 and skipped.json()["code"] == 40911

    request = {"plan_id": first["plan_id"], "confirm_amount": first["due_amount"]}
    result = data(post(client, path + "/repay", request, key="pay-overdue"))
    assert result["penalty"] == "1.41" and result["balance_after"] == "15932.40"
    order, = data(client.get(BASE + path + "/repayments", headers=client.borrower))
    assert order["repay_type"] == 3 and order["penalty"] == "1.41"
    assert data(client.get(report_url, headers=client.admin)) == []


@pytest.mark.parametrize("operation", ["LEND", "REPAY", "SETTLE"])
def test_ledger_write_rolls_back_after_flush(ledger, monkeypatch, operation):
    client, sessions, _ = ledger
    app_id = approve_and_sign(client, REQUEST, "apply")
    app_path = f"/applications/{app_id}"
    path = f"/admin{app_path}/lend"
    actor = client.admin
    payload = None
    if operation != "LEND":
        data(post(client, path, key="initial-lend", actor=actor))
        actor = client.borrower
    if operation == "REPAY":
        set_first_due_date(sessions, app_id)
        plan = data(client.get(BASE + app_path + "/plans", headers=actor))[0]
        path = app_path + "/repay"
        payload = {"plan_id": plan["plan_id"], "confirm_amount": plan["due_amount"]}
    if operation == "SETTLE":
        quote = data(client.get(BASE + app_path + "/settlement-quote", headers=actor))
        path = app_path + "/settle"
        payload = {"confirm_amount": quote["total_amount"]}

    paths = (app_path, app_path + "/plans", app_path + "/repayments", "/accounts/me", "/accounts/me/flows", "/messages")

    def ledger_state():
        return [data(client.get(BASE + endpoint, headers=client.borrower)) for endpoint in paths]

    before = ledger_state()
    save = ledger_api.idem_save

    def fail_after_flush(db, *args, **kwargs):
        save(db, *args, **kwargs)
        db.flush()
        raise RuntimeError("injected failure before commit")

    with monkeypatch.context() as patch:
        patch.setattr(ledger_api, "idem_save", fail_after_flush)
        with pytest.raises(RuntimeError, match="injected failure before commit"):
            post(client, path, payload, key="retry", actor=actor)
    assert ledger_state() == before
    lookup = BASE + "/business-requests/result"
    params = {"operation": operation, "key": "retry"}
    assert data(client.get(lookup, headers=actor, params=params))["found"] is False

    confirmed = data(post(client, path, payload, key="retry", actor=actor))
    assert data(post(client, path, payload, key="retry", actor=actor)) == confirmed
    assert data(client.get(lookup, headers=actor, params=params))["result"] == confirmed
    after = ledger_state()
    assert after[4]["total"] == before[4]["total"] + 1
    assert after[5]["total"] == before[5]["total"] + 1


@pytest.mark.parametrize("keys, statuses", [(("same", "same"), [200, 200]), (("one", "two"), [200, 409])])
def test_concurrent_lending_credits_once(ledger, keys, statuses):
    client, _, _ = ledger
    app_id = approve_and_sign(client, REQUEST, "apply")
    path = f"/admin/applications/{app_id}/lend"
    start = Barrier(2, timeout=5)

    def lend(key):
        start.wait()
        return post(client, path, key=key, actor=client.admin)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lend, keys))
    assert sorted(response.status_code for response in responses) == statuses
    if keys[0] == keys[1]:
        assert data(responses[0]) == data(responses[1])
    plans = data(client.get(f"{BASE}/applications/{app_id}/plans", headers=client.borrower))
    flows = data(client.get(BASE + "/accounts/me/flows", headers=client.borrower))["items"]
    account = data(client.get(BASE + "/accounts/me", headers=client.borrower))
    assert len(plans) == 12 and len(flows) == 2
    assert flows[0]["amount"] == "12000.00" and flows[0]["direction"] == "IN"
    assert account["balance"] == "17000.00" and account["occupied_credit"] == "12000.00"


def test_signing_at_deadline_expires_application(ledger, monkeypatch):
    client, _, _ = ledger
    app_id = data(post(client, "/applications", REQUEST, key="apply"))["application_id"]
    reviewed = data(post(client, f"/admin/applications/{app_id}/audit", {"decision": "APPROVE"},
                         key="audit", actor=client.admin))
    deadline = datetime.fromisoformat(reviewed["sign_deadline"]).replace(tzinfo=None)
    monkeypatch.setattr(ledger_api, "business_time", lambda: deadline)
    path = f"/applications/{app_id}"
    late = post(client, path + "/sign", {"confirmed": True}, key="sign")
    assert late.status_code == 409 and late.json()["code"] == 40905
    assert data(client.get(BASE + path, headers=client.borrower))["status"] == 7
    assert post(client, "/admin" + path + "/lend", key="lend", actor=client.admin).status_code == 409


def test_blacklist_allows_existing_repayment_and_freeze_revokes_session(ledger):
    client, sessions, _ = ledger
    lent = deposit_loan(client)
    pending = approve_and_sign(client, REQUEST, "pending")
    data(client.put(BASE + "/admin/blacklist/1", headers=client.admin, json={"reason": "Test blacklist"}))
    assert post(client, "/applications", REQUEST, key="blocked").status_code == 403
    assert post(client, f"/admin/applications/{pending}/lend", key="blocked", actor=client.admin).status_code == 403

    set_first_due_date(sessions, lent)
    path = f"/applications/{lent}"
    first = data(client.get(BASE + path + "/plans", headers=client.borrower))[0]
    data(post(client, path + "/repay", {"plan_id": first["plan_id"], "confirm_amount": first["due_amount"]}, key="pay"))

    status_url = BASE + "/admin/users/1/status"
    data(client.put(status_url, headers=client.admin, json={"frozen": True}))
    assert client.get(BASE + path, headers=client.borrower).status_code == 403
    data(client.put(status_url, headers=client.admin, json={"frozen": False}))
    assert client.get(BASE + path, headers=client.borrower).status_code == 401
    assert data(client.get(BASE + path, headers=login(client, "borrower")))["status"] == 3


def test_product_edits_keep_existing_application_rules(ledger):
    client, _, _ = ledger
    app_id = data(post(client, "/applications", REQUEST, key="apply"))["application_id"]
    route = BASE + "/admin/products/1"
    updated = {"name": "Changed", "min_amount": "1000.00", "max_amount": "50000.00", "annual_rate": "20.0000",
               "min_term": 3, "max_term": 24, "repay_type": 3, "penalty_daily_rate": "0.2000",
               "prepay_fee_rate": "2.0000"}
    data(client.patch(route, headers=client.admin, json=updated))
    data(client.put(route + "/status", headers=client.admin, json={"status": 0}))
    assert post(client, "/loans/quote", REQUEST, key="quote").status_code == 404

    path = f"/applications/{app_id}"
    data(post(client, "/admin" + path + "/audit", {"decision": "APPROVE"}, key="audit", actor=client.admin))
    data(post(client, path + "/sign", {"confirmed": True}, key="sign"))
    data(post(client, "/admin" + path + "/lend", key="lend", actor=client.admin))
    app = data(client.get(BASE + path, headers=client.borrower))
    assert app["rule_snapshot"] == {"annual_rate": "12.0000", "repay_type": 1, "penalty_daily_rate": "0.0500",
                                    "prepay_fee_rate": "0.0000", "term": 12}
    assert data(client.get(BASE + path + "/plans", headers=client.borrower))[0]["due_amount"] == "1066.19"


def test_messages_can_page_past_first_100(ledger):
    client, sessions, _ = ledger
    with sessions.begin() as db:
        db.add_all(Message(user_id=1, title=f"Message {number}", content="Test") for number in range(101))
        db.add(Message(user_id=2, title="Another user's message", content="Test"))

    response = client.get(BASE + "/messages", headers=client.borrower, params={"offset": 100, "limit": 20})
    page = data(response)
    assert page["total"] == 101
    assert [row["title"] for row in page["items"]] == ["Message 0"]
    oldest, = page["items"]
    read_path = f"{BASE}/messages/{oldest['id']}/read"
    assert client.put(read_path, headers=client.admin).status_code == 404
    for _ in range(2):
        assert data(client.put(read_path, headers=client.borrower))["unread"] == 100
    assert data(client.get(BASE + "/messages/unread-count", headers=client.borrower))["unread"] == 100


def test_web_registration_identity_roles_and_session(ledger, monkeypatch):
    monkeypatch.setattr(config, "SMS_MODE", "demo")
    client, _, _ = ledger
    new_user = {"username": "registered", "phone": "13900000019", "password": "test-password", "code": "888888"}
    data(client.post(BASE + "/auth/register", json=new_user))
    assert client.post(BASE + "/auth/register", json=new_user).status_code == 409
    assert client.post(BASE + "/auth/login", json={"username": "admin", "password": "test-password"}).status_code == 403
    tokens = data(client.post(BASE + "/auth/login", json=new_user))
    registered = {"Authorization": "Bearer " + tokens["access_token"]}
    assert client.get(BASE + "/admin/applications", headers=registered).status_code == 403
    assert post(client, "/applications", REQUEST, key="unverified", actor=registered).status_code == 403

    png = b"\x89PNG\r\n\x1a\n"
    f = data(client.post(BASE + "/files", files={"file": ("test.png", png, "image/png")}, headers=registered))
    file_url = BASE + f"/files/{f['file_id']}"
    assert client.get(file_url, headers=registered).content == png
    assert client.get(file_url, headers=client.borrower).status_code == 404
    identity = {"real_name": "Demo Name", "id_card": "TEST-0001-4321", "file_id": f["file_id"]}
    profile = data(post(client, "/users/me/identity", identity, key="verify", actor=registered))
    assert profile["verified"] is True
    assert profile["id_card_masked"] == "****4321" and "id_card" not in profile

    app = data(post(client, "/applications", REQUEST, key="new-apply", actor=registered))
    app_id = app["application_id"]
    assert client.get(BASE + f"/applications/{app_id}", headers=client.borrower).status_code == 404
    assert data(client.get(BASE + f"/admin/applications/{app_id}", headers=client.admin))["application_id"] == app_id
    page = data(client.get(BASE + "/admin/applications", headers=client.admin, params={"offset": 1, "limit": 1}))
    assert page["items"] == [] and page["total"] == 1
    params = {"operation": "APPLICATION_CREATE", "key": "new-apply"}
    assert data(client.get(BASE + "/business-requests/result", headers=registered, params=params))["result"] == app

    refresh = data(client.post(BASE + "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}))
    assert client.get(BASE + "/users/me", headers=registered).status_code == 401
    refreshed = {"Authorization": "Bearer " + refresh["access_token"]}
    assert data(client.get(BASE + "/users/me", headers=refreshed))["verified"]
    data(client.post(BASE + "/auth/logout", json={"refresh_token": refresh["refresh_token"]}))
    assert client.get(BASE + "/users/me", headers=refreshed).status_code == 401
