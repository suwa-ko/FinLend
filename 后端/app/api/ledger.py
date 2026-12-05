from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from typing import Literal, Optional
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db, get_write_db
from app.core.roles import ROLE_ADMIN, ROLE_BORROWER
from app.models.ledger import (
    TAccount, TAccountFlow, TBusinessRequest, TLoanApplication,
    TRepaymentOrder, TRepaymentPlan, TRepaymentRecord,
)
from app.models.loan_product import LoanProduct
from app.models.user import User
from app.models.user_profile import UserProfile, VERIFY_VERIFIED
from app.services.blacklist import is_blacklisted
from app.services.engine import accrue_penalty, generate_schedule, q2, settle_quote
from app.services.message import MESSAGE_APPROVAL, MESSAGE_REPAYMENT, MESSAGE_SYSTEM, create_message

router = APIRouter(prefix="/api/v1", tags=["借贷账务"])
BUSINESS_TZ = timezone(timedelta(hours=8))


def business_time() -> datetime:
    return datetime.now(BUSINESS_TZ).replace(tzinfo=None)


def eligible_to_borrow(db: Session, user: User) -> bool:
    verified = db.scalar(select(UserProfile.verify_status).where(UserProfile.user_id == user.id))
    return user.role == ROLE_BORROWER and user.is_active and verified == VERIFY_VERIFIED and not is_blacklisted(user.id, db=db)


def biz_error(code: int, message: str, http: int | None = None):
    return JSONResponse(status_code=http or code // 100, content={"code": code, "message": message, "data": None})


def ok(data):
    return {"code": 0, "message": "ok", "data": data}


def gen_no(prefix: str) -> str:
    return f"{prefix}{business_time().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"


def apply_to_dict(db: Session, a: TLoanApplication) -> dict:
    product = db.get(LoanProduct, a.product_id)
    user = db.get(User, a.user_id)
    return {
        "user_id": str(user.id), "username": user.username, "product_name": product.name,
        "created_at": a.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "rule_snapshot": {"annual_rate": f"{a.annual_rate:.4f}", "repay_type": a.repay_type,
                          "penalty_daily_rate": f"{a.penalty_daily_rate:.4f}",
                          "prepay_fee_rate": f"{a.prepay_fee_rate:.4f}", "term": a.term},
        "application_id": str(a.id),
        "apply_no": a.apply_no,
        "product_id": str(a.product_id),
        "amount": f"{a.amount:.2f}",
        "term": a.term,
        "annual_rate": f"{a.annual_rate:.4f}",
        "penalty_daily_rate": f"{a.penalty_daily_rate:.4f}",
        "prepay_fee_rate": f"{a.prepay_fee_rate:.4f}",
        "repay_type": a.repay_type,
        "purpose": a.purpose,
        "status": a.status,
        "audit_opinion": a.audit_opinion,
        "sign_deadline": a.sign_deadline.replace(tzinfo=BUSINESS_TZ).isoformat() if a.sign_deadline else None,
        "signed_at": a.signed_at.isoformat() if a.signed_at else None,
        "lend_time": a.lend_time.isoformat() if a.lend_time else None,
        "finish_time": a.finish_time.isoformat() if a.finish_time else None,
    }


def plan_to_dict(p: TRepaymentPlan) -> dict:
    unpaid_prin = q2(p.principal - p.paid_principal)
    unpaid_int = q2(p.interest - p.paid_interest - p.waived_interest)
    unpaid_pen = q2(p.penalty - p.paid_penalty)
    return {
        "plan_id": str(p.id),
        "period_no": p.period_no,
        "due_date": p.due_date.isoformat(),
        "principal": f"{p.principal:.2f}",
        "interest": f"{p.interest:.2f}",
        "paid_principal": f"{p.paid_principal:.2f}",
        "paid_interest": f"{p.paid_interest:.2f}",
        "paid_penalty": f"{p.paid_penalty:.2f}",
        "penalty": f"{p.penalty:.2f}",
        "waived_interest": f"{p.waived_interest:.2f}",
        "unpaid_principal": f"{unpaid_prin:.2f}",
        "unpaid_interest": f"{unpaid_int:.2f}",
        "unpaid_penalty": f"{unpaid_pen:.2f}",
        "due_amount": f"{q2(unpaid_prin + unpaid_int + unpaid_pen):.2f}",
        "status": p.status,
    }


# ---------------------------------------------------------------------------
# 幂等工具
# ---------------------------------------------------------------------------
def request_fingerprint(payload: BaseModel | None = None, *, application_id: int | None = None) -> str:
    data = {
        "application_id": application_id,
        "payload": payload.model_dump(mode="json") if payload is not None else None,
    }
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def idem_lookup(db: Session, actor: User, operation: str, key: Optional[str], body_hash: str):
    """重放已保存结果。旧版摘要无法统一验证时，保留原记录并要求查询。"""
    if not key:
        raise HTTPException(400, {"code": 40001, "message": "missing Idempotency-Key"})
    if len(key) > 64:
        raise HTTPException(400, {"code": 40001, "message": "Idempotency-Key 不能超过 64 字符"})
    row = find_request(db, actor, operation, key)
    if row:
        if row.request_hash != body_hash:
            return biz_error(40901, "幂等键冲突：相同 key 请求内容不同", 409)
        return JSONResponse(status_code=row.http_status, content=json.loads(row.response_json))
    return None


def find_request(db: Session, actor: User, operation: str, key: str):
    return db.scalar(select(TBusinessRequest).where(
            TBusinessRequest.actor_type == ("ADMIN" if actor.role == ROLE_ADMIN else "USER"),
            TBusinessRequest.actor_id == actor.id,
            TBusinessRequest.operation == operation,
            TBusinessRequest.idempotency_key == key,
    ))


@router.get("/business-requests/result")
def request_result(operation: str, key: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = find_request(db, actor, operation, key)
    return ok({"found": row is not None, "result": json.loads(row.response_json)["data"] if row else None})


def idem_save(db: Session, actor: User, operation: str, key: str, body_hash: str,
              resource_id: Optional[int], response: dict, http_status: int = 200):
    db.add(TBusinessRequest(
        actor_type=("ADMIN" if actor.role == ROLE_ADMIN else "USER"),
        actor_id=actor.id, operation=operation, idempotency_key=key,
        request_hash=body_hash, resource_id=resource_id,
        response_json=json.dumps(response, ensure_ascii=False, default=str),
        http_status=http_status,
    ))


# ---------------------------------------------------------------------------
# Pydantic 请求
# ---------------------------------------------------------------------------
class QuoteReq(BaseModel):
    product_id: int
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    term: int


class ApplicationCreateReq(BaseModel):
    product_id: int
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    term: int
    purpose: Optional[str] = Field(default=None, max_length=200)


class SignReq(BaseModel):
    confirmed: bool


class AuditReq(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    opinion: Optional[str] = Field(default=None, max_length=200)


class RepayReq(BaseModel):
    plan_id: int
    confirm_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class SettleReq(BaseModel):
    confirm_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


# ---------------------------------------------------------------------------
# 接口：试算 A03
# ---------------------------------------------------------------------------
@router.post("/loans/quote")
def quote(req: QuoteReq, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    product = db.get(LoanProduct, req.product_id)
    if not product or not product.is_active:
        return biz_error(40401, "产品不存在或已下架")
    P = req.amount
    if not (product.min_amount <= P <= product.max_amount):
        return biz_error(42201, "金额不在产品区间")
    if not (product.min_term <= req.term <= product.max_term):
        return biz_error(42202, "期数不在产品区间")
    items = generate_schedule(P, product.annual_rate_min, req.term, product.repay_type, business_time().date())
    total_interest = q2(sum((it.interest for it in items), Decimal("0")))
    return ok({
        "product_id": str(product.id),
        "amount": f"{P:.2f}",
        "term": req.term,
        "repay_type": product.repay_type,
        "annual_rate": f"{product.annual_rate_min:.4f}",
        "total_amount": f"{q2(P + total_interest):.2f}",
        "total_interest": f"{total_interest:.2f}",
        "first_due_date": items[0].due_date.isoformat(),
        "schedule": [
            {"term_no": it.period_no, "due_date": it.due_date.isoformat(),
             "principal": f"{it.principal:.2f}", "interest": f"{it.interest:.2f}",
             "amount": f"{q2(it.principal + it.interest):.2f}"}
            for it in items
        ],
    })


# ---------------------------------------------------------------------------
# 接口：申请 A04
# ---------------------------------------------------------------------------
@router.post("/applications", status_code=201)
def create_application(req: ApplicationCreateReq,
                       actor: User = Depends(get_current_user),
                       db: Session = Depends(get_write_db),
                       idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(req)
    cached = idem_lookup(db, actor, "APPLICATION_CREATE", idempotency_key, body_hash)
    if cached:
        return cached

    product = db.get(LoanProduct, req.product_id)
    if not product or not product.is_active:
        return biz_error(40401, "产品不存在或已下架")
    P = req.amount
    if not (product.min_amount <= P <= product.max_amount):
        return biz_error(42201, "金额不在产品区间")
    if not (product.min_term <= req.term <= product.max_term):
        return biz_error(42202, "期数不在产品区间")

    if not eligible_to_borrow(db, actor):
        return biz_error(40302, "仅已实名且正常的账户可申请借款", 403)
    if P > actor.credit_line - occupied_principal(db, actor.id):
        return biz_error(40907, "可用额度不足", 409)

    # 同一用户只允许一笔待审核（§3.4）
    pending = db.execute(
        select(TLoanApplication).where(
            TLoanApplication.user_id == actor.id,
            TLoanApplication.status == 0,
        )
    ).scalar_one_or_none()
    if pending:
        return biz_error(40902, "已有待审核申请，请先处理")

    app = TLoanApplication(
        apply_no=gen_no("LA"), user_id=actor.id, product_id=product.id,
        amount=P, term=req.term, annual_rate=product.annual_rate_min,
        penalty_daily_rate=product.penalty_daily_rate, prepay_fee_rate=product.prepay_fee_rate,
        repay_type=product.repay_type, purpose=req.purpose, status=0,
    )
    db.add(app)
    db.flush()
    result = ok({"application_id": str(app.id), "apply_no": app.apply_no, "status": 0,
                 "rule_snapshot": {
                     "annual_rate": f"{app.annual_rate:.4f}",
                     "penalty_daily_rate": f"{app.penalty_daily_rate:.4f}",
                     "prepay_fee_rate": f"{app.prepay_fee_rate:.4f}",
                     "repay_type": app.repay_type,
                 }})
    idem_save(db, actor, "APPLICATION_CREATE", idempotency_key, body_hash, app.id, result, http_status=201)
    db.commit()
    return result


def application_page(db, stmt, offset, limit):
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(TLoanApplication.id.desc()).limit(limit).offset(offset))
    return ok({"items": [apply_to_dict(db, a) for a in rows], "total": total, "limit": limit, "offset": offset})


@router.get("/applications")
def list_my_applications(actor: User = Depends(get_current_user), db: Session = Depends(get_db),
                         offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    stmt = select(TLoanApplication).where(TLoanApplication.user_id == actor.id)
    return application_page(db, stmt, offset, limit)


@router.get("/applications/{app_id}")
def my_application_detail(app_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(TLoanApplication, app_id)
    if not a or (a.user_id != actor.id and actor.role != ROLE_ADMIN):
        return biz_error(40404, "申请不存在")
    return ok(apply_to_dict(db, a))


@router.post("/applications/{app_id}/cancel")
def cancel_application(app_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_write_db),
                       idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(application_id=app_id)
    cached = idem_lookup(db, actor, "CANCEL_APPLICATION", idempotency_key, body_hash)
    if cached:
        return cached
    a = db.get(TLoanApplication, app_id)
    if not a or a.user_id != actor.id:
        return biz_error(40404, "申请不存在")
    if a.status != 0:
        return biz_error(40903, f"仅待审核申请可撤销（当前状态 {a.status}）")
    a.status = 6
    result = ok(apply_to_dict(db, a))
    idem_save(db, actor, "CANCEL_APPLICATION", idempotency_key, body_hash, a.id, result)
    db.commit()
    return result


@router.post("/applications/{app_id}/sign")
def sign_application(app_id: int, req: SignReq, actor: User = Depends(get_current_user),
                     db: Session = Depends(get_write_db), idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(req, application_id=app_id)
    cached = idem_lookup(db, actor, "SIGN_APPLICATION", idempotency_key, body_hash)
    if cached:
        return cached
    if not req.confirmed:
        return biz_error(42203, "必须 confirmed=true 确认签约")
    a = db.get(TLoanApplication, app_id)
    if not a or a.user_id != actor.id:
        return biz_error(40404, "申请不存在")
    if a.status != 1:
        return biz_error(40904, f"仅待签约状态可签约（当前 {a.status}）")
    if a.sign_deadline and business_time() >= a.sign_deadline:
        a.status = 7
        db.commit()
        return biz_error(40905, "签约已超时", 409)
    a.status = 2  # 待放款
    a.signed_at = business_time()
    create_message(a.user_id, MESSAGE_SYSTEM, "签约成功", a.apply_no, db=db)
    result = ok(apply_to_dict(db, a))
    idem_save(db, actor, "SIGN_APPLICATION", idempotency_key, body_hash, a.id, result)
    db.commit()
    return result


# ---------------------------------------------------------------------------
# 接口：管理员审批 A04 / 放款 A05
# ---------------------------------------------------------------------------
@router.get("/admin/applications")
def admin_list_applications(actor: User = Depends(require_admin), db: Session = Depends(get_db),
                            status: Optional[int] = None, offset: int = Query(0, ge=0),
                            limit: int = Query(20, ge=1, le=100)):
    stmt = select(TLoanApplication)
    if status is not None:
        stmt = stmt.where(TLoanApplication.status == status)
    return application_page(db, stmt, offset, limit)


@router.get("/admin/applications/{app_id}")
def admin_application_detail(app_id: int, actor: User = Depends(require_admin), db: Session = Depends(get_db)):
    return my_application_detail(app_id, actor, db)


@router.post("/admin/applications/{app_id}/audit")
def admin_audit(app_id: int, req: AuditReq, actor: User = Depends(require_admin),
                db: Session = Depends(get_write_db), idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(req, application_id=app_id)
    cached = idem_lookup(db, actor, "AUDIT_APPLICATION", idempotency_key, body_hash)
    if cached:
        return cached
    a = db.get(TLoanApplication, app_id)
    if not a:
        return biz_error(40404, "申请不存在")
    if a.status != 0:
        return biz_error(40906, f"仅待审核申请可审批（当前 {a.status}）")

    if req.decision == "APPROVE":
        # 校验额度：可用额度 = credit_line - 已放款未还本金
        user = db.get(User, a.user_id)
        used_principal = occupied_principal(db, user.id)
        if user.credit_line - used_principal < a.amount:
            return biz_error(40907, "可用额度不足，无法通过审批")
        a.status = 1  # 待签约
        a.sign_deadline = business_time() + timedelta(hours=72)
    else:
        if not (req.opinion or "").strip():
            return biz_error(42204, "拒绝必须填写意见")
        a.status = 5
    a.auditor_id = actor.id
    a.audit_opinion = req.opinion
    a.audit_time = business_time()
    create_message(a.user_id, MESSAGE_APPROVAL, "申请已通过" if a.status == 1 else "申请已拒绝", a.apply_no, db=db)
    result = ok(apply_to_dict(db, a))
    idem_save(db, actor, "AUDIT_APPLICATION", idempotency_key, body_hash, a.id, result)
    db.commit()
    return result


@router.post("/admin/applications/{app_id}/lend")
def admin_lend(app_id: int, actor: User = Depends(require_admin), db: Session = Depends(get_write_db),
               idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(application_id=app_id)
    cached = idem_lookup(db, actor, "LEND", idempotency_key, body_hash)
    if cached:
        return cached
    a = db.get(TLoanApplication, app_id)
    if not a:
        return biz_error(40404, "申请不存在")
    if a.status != 2:
        return biz_error(40908, f"仅待放款申请可放款（当前 {a.status}）")
    user = db.get(User, a.user_id)
    if not eligible_to_borrow(db, user):
        return biz_error(40302, "仅已实名且正常的账户可放款", 403)
    if a.amount > user.credit_line - occupied_principal(db, user.id):
        return biz_error(40907, "放款时可用额度不足", 409)

    # 生成还款计划
    today = business_time().date()
    items = generate_schedule(a.amount, a.annual_rate, a.term, a.repay_type, today)
    for it in items:
        db.add(TRepaymentPlan(
            application_id=a.id, user_id=a.user_id, period_no=it.period_no,
            due_date=it.due_date, principal=it.principal, interest=it.interest,
            last_penalty_date=it.due_date, status=2 if it.principal + it.interest == 0 else 0,
        ))

    # 账户入账
    account = db.scalar(select(TAccount).where(TAccount.user_id == a.user_id))
    if account is None:
        account = TAccount(user_id=a.user_id, balance=Decimal("0"), version=0)
        db.add(account)
    account.balance = q2(account.balance + a.amount)
    account.version += 1
    db.add(TAccountFlow(
        user_id=a.user_id, amount=a.amount, balance_after=account.balance,
        type=2, business_no=f"LEND:{a.apply_no}", remark=f"放款 {a.apply_no}",
    ))

    a.status = 3
    a.lend_time = business_time()
    create_message(a.user_id, MESSAGE_SYSTEM, "放款成功", a.apply_no, db=db)
    result = ok({"application_id": str(a.id), "apply_no": a.apply_no, "status": 3,
                 "balance_after": f"{account.balance:.2f}",
                 "plans_generated": len(items)})
    idem_save(db, actor, "LEND", idempotency_key, body_hash, a.id, result)
    db.commit()
    return result


# ---------------------------------------------------------------------------
# 接口：账户 A05
# ---------------------------------------------------------------------------
def occupied_principal(db: Session, user_id: int) -> Decimal:
    plans = db.execute(
        select(TRepaymentPlan).join(TLoanApplication,
                                    TRepaymentPlan.application_id == TLoanApplication.id)
        .where(TLoanApplication.user_id == user_id,
               TLoanApplication.status == 3,
               TRepaymentPlan.status != 2)
    ).scalars().all()
    return sum((q2(p.principal - p.paid_principal) for p in plans), Decimal("0"))


@router.get("/accounts/me")
def account_overview(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    account = db.scalar(select(TAccount).where(TAccount.user_id == actor.id))
    user = actor
    occupied = occupied_principal(db, user.id)
    available = max(Decimal("0.00"), q2(user.credit_line - occupied))
    return ok({
        "balance": f"{account.balance if account else Decimal(0):.2f}",
        "credit_line": f"{user.credit_line:.2f}",
        "occupied_credit": f"{occupied:.2f}",
        "available_credit": f"{available:.2f}",
    })


@router.get("/accounts/me/flows")
def account_flows(actor: User = Depends(get_current_user), db: Session = Depends(get_db),
                  offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
    rows = db.execute(
        select(TAccountFlow).where(TAccountFlow.user_id == actor.id)
        .order_by(TAccountFlow.id.desc()).limit(limit).offset(offset)
    ).scalars().all()
    total = db.scalar(select(func.count(TAccountFlow.id)).where(TAccountFlow.user_id == actor.id))
    return ok({
        "items": [{"flow_id": str(r.id), "amount": f"{abs(r.amount):.2f}",
                   "balance_after": f"{r.balance_after:.2f}", "type": r.type,
                   "direction": "IN" if r.amount >= 0 else "OUT",
                   "created_at": r.created_at.replace(tzinfo=timezone.utc).isoformat(),
                   "biz_no": r.business_no, "remark": r.remark} for r in rows],
        "total": total, "offset": offset, "limit": limit,
    })


# ---------------------------------------------------------------------------
# 接口：还款计划与记录 A06
# ---------------------------------------------------------------------------
@router.get("/applications/{app_id}/plans")
def list_plans(app_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(TLoanApplication, app_id)
    if not a or (a.user_id != actor.id and actor.role != ROLE_ADMIN):
        return biz_error(40404, "申请不存在")
    plans = accrue_for_application(db, a, business_time().date())
    return ok([plan_to_dict(p) for p in plans])


@router.get("/applications/{app_id}/repayments")
def list_repayments(app_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(TLoanApplication, app_id)
    if not a or (a.user_id != actor.id and actor.role != ROLE_ADMIN):
        return biz_error(40404, "申请不存在")
    orders = db.execute(
        select(TRepaymentOrder).where(TRepaymentOrder.application_id == app_id)
        .order_by(TRepaymentOrder.id)
    ).scalars().all()
    result = []
    for o in orders:
        records = db.execute(
            select(TRepaymentRecord).where(TRepaymentRecord.order_id == o.id)
        ).scalars().all()
        result.append({
            "repay_no": o.repay_no, "amount": f"{o.amount:.2f}",
            "prepay_fee": f"{o.prepay_fee:.2f}", "repay_type": o.repay_type,
            "created_at": o.repay_time.replace(tzinfo=BUSINESS_TZ).isoformat(),
            **{key: f"{sum(getattr(r, key) for r in records):.2f}" for key in ("principal", "interest", "penalty")},
            "items": [{"plan_id": str(r.plan_id), "principal": f"{r.principal:.2f}",
                       "interest": f"{r.interest:.2f}", "penalty": f"{r.penalty:.2f}",
                       "waived_interest": f"{r.waived_interest:.2f}"} for r in records],
        })
    return ok(result)


# ---------------------------------------------------------------------------
# 罚息补算服务（还款前/定时任务调用）
# ---------------------------------------------------------------------------
def accrue_plan(p: TRepaymentPlan, daily_rate: Decimal, today: date) -> None:
    if p.status != 2 and today > p.due_date:
        remaining = q2(p.principal - p.paid_principal)
        penalty, p.last_penalty_date = accrue_penalty(remaining, daily_rate, p.last_penalty_date, today)
        p.penalty = q2(p.penalty + penalty)
        p.status = 3


def accrue_for_application(db: Session, a: TLoanApplication, today: date) -> list[TRepaymentPlan]:
    plans = db.scalars(
        select(TRepaymentPlan).where(TRepaymentPlan.application_id == a.id)
        .order_by(TRepaymentPlan.period_no)
    ).all()
    for p in plans:
        accrue_plan(p, a.penalty_daily_rate, today)
    return plans


# ---------------------------------------------------------------------------
# 接口：按期还款
# ---------------------------------------------------------------------------
@router.post("/applications/{app_id}/repay")
def repay(app_id: int, req: RepayReq, actor: User = Depends(get_current_user),
          db: Session = Depends(get_write_db), idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(req, application_id=app_id)
    cached = idem_lookup(db, actor, "REPAY", idempotency_key, body_hash)
    if cached:
        return cached
    a = db.get(TLoanApplication, app_id)
    if not a or a.user_id != actor.id:
        return biz_error(40404, "申请不存在")
    if a.status != 3:
        return biz_error(40909, f"仅已放款订单可还款（当前 {a.status}）")

    today = business_time().date()
    plans = [p for p in accrue_for_application(db, a, today) if p.status != 2]
    if not plans:
        return biz_error(40910, "该借款已全部结清")
    earliest = plans[0]
    if earliest.due_date > today:
        return biz_error(40916, "最早未还期尚未到期，如需提前还款请使用整笔结清", 409)
    if earliest.id != req.plan_id:
        return biz_error(40911, f"请先偿还最早到期的第 {earliest.period_no} 期", 409)

    unpaid_prin = q2(earliest.principal - earliest.paid_principal)
    unpaid_int = q2(earliest.interest - earliest.paid_interest - earliest.waived_interest)
    unpaid_pen = q2(earliest.penalty - earliest.paid_penalty)
    due_total = q2(unpaid_prin + unpaid_int + unpaid_pen)

    if req.confirm_amount != due_total:
        return biz_error(40912, f"金额不符，应还 {due_total}，请刷新报价", 409)

    account = db.execute(select(TAccount).where(TAccount.user_id == a.user_id)).scalar_one()
    if account.balance < due_total:
        return biz_error(40913, "账户余额不足")

    # 扣款
    account.balance = q2(account.balance - due_total)
    account.version += 1

    order = TRepaymentOrder(
        repay_no=gen_no("RP"), application_id=app_id, user_id=a.user_id,
        amount=due_total, prepay_fee=Decimal("0.00"), repay_type=3 if earliest.due_date < today else 1,
        repay_time=business_time(),
    )
    db.add(order)
    db.flush()
    db.add(TRepaymentRecord(
        order_id=order.id, plan_id=earliest.id, user_id=a.user_id,
        principal=unpaid_prin, interest=unpaid_int, penalty=unpaid_pen,
    ))
    earliest.paid_principal = q2(earliest.paid_principal + unpaid_prin)
    earliest.paid_interest = q2(earliest.paid_interest + unpaid_int)
    earliest.paid_penalty = q2(earliest.paid_penalty + unpaid_pen)
    earliest.status = 2

    db.add(TAccountFlow(
        user_id=a.user_id, amount=-due_total, balance_after=account.balance,
        type=3, business_no=f"REPAY:{order.repay_no}", remark=f"还款第{earliest.period_no}期",
    ))

    if len(plans) == 1:
        a.status = 4
        a.finish_time = business_time()

    create_message(a.user_id, MESSAGE_REPAYMENT, "还款成功", order.repay_no, db=db)
    result = ok({"repay_no": order.repay_no, "plan_id": str(earliest.id),
                 "period_no": earliest.period_no,
                 "amount": f"{due_total:.2f}", "principal": f"{unpaid_prin:.2f}",
                 "interest": f"{unpaid_int:.2f}", "penalty": f"{unpaid_pen:.2f}",
                 "balance_after": f"{account.balance:.2f}"})
    idem_save(db, actor, "REPAY", idempotency_key, body_hash, order.id, result)
    db.commit()
    return result


# ---------------------------------------------------------------------------
# 接口：提前结清报价 + 确认
# ---------------------------------------------------------------------------
def calculate_settlement(
    db: Session, a: TLoanApplication, today: date
) -> tuple[dict[str, Decimal], list[TRepaymentPlan], TRepaymentPlan | None]:
    plans = accrue_for_application(db, a, today)
    unpaid_prin_total = Decimal("0")
    due_interest = Decimal("0")
    due_penalty = Decimal("0")
    future_interest = Decimal("0")
    unpaid_plans = [p for p in plans if p.status != 2]

    for p in unpaid_plans:
        unpaid_prin_total += q2(p.principal - p.paid_principal)
        unpaid_interest = q2(p.interest - p.paid_interest - p.waived_interest)
        if p.due_date <= today:  # 已到期（含当日）
            due_interest += unpaid_interest
            due_penalty += q2(p.penalty - p.paid_penalty)
        else:
            future_interest += unpaid_interest

    # 下一笔未到期计划
    next_plan = next((p for p in unpaid_plans if p.due_date > today), None)
    if next_plan:
        # 起息日 = 上期 due_date，首期为放款日 lend_time.date()
        idx = plans.index(next_plan)
        start_of_period = plans[idx - 1].due_date if idx > 0 else a.lend_time.date()
        days_elapsed = (today - start_of_period).days
        next_rem = q2(sum(
            q2(x.principal - x.paid_principal) for x in plans[idx:]
        ))
        q = settle_quote(
            principal=unpaid_prin_total, due_interest=due_interest, due_penalty=due_penalty,
            next_period_begin_rem=next_rem, next_period_rate=a.annual_rate,
            days_elapsed_in_next=days_elapsed,
            next_period_planned_interest=q2(next_plan.interest - next_plan.paid_interest - next_plan.waived_interest),
            prepay_fee_rate=a.prepay_fee_rate,
        )
    else:
        # 已到最后到期日，按全额到期结清，不收提前结清费
        q = settle_quote(
            principal=unpaid_prin_total, due_interest=due_interest, due_penalty=due_penalty,
            next_period_begin_rem=Decimal("0"), next_period_rate=a.annual_rate,
            days_elapsed_in_next=0, next_period_planned_interest=Decimal("0"),
            prepay_fee_rate=a.prepay_fee_rate, already_at_last_due=True,
        )

    q["waived_interest"] = q2(future_interest - q["current_interest"])
    return q, unpaid_plans, next_plan


@router.get("/applications/{app_id}/settlement-quote")
def settlement_quote(app_id: int, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(TLoanApplication, app_id)
    if not a or a.user_id != actor.id:
        return biz_error(40404, "申请不存在")
    if a.status != 3:
        return biz_error(40914, f"仅已放款订单可提前结清（当前 {a.status}）")

    today = business_time().date()
    q, _, _ = calculate_settlement(db, a, today)
    return ok({"business_date": today.isoformat(), **{k: f"{v:.2f}" for k, v in q.items()}})


@router.post("/applications/{app_id}/settle")
def settle(app_id: int, req: SettleReq, actor: User = Depends(get_current_user),
           db: Session = Depends(get_write_db), idempotency_key: Optional[str] = Header(None)):
    body_hash = request_fingerprint(req, application_id=app_id)
    cached = idem_lookup(db, actor, "SETTLE", idempotency_key, body_hash)
    if cached:
        return cached
    a = db.get(TLoanApplication, app_id)
    if not a or a.user_id != actor.id:
        return biz_error(40404, "申请不存在")
    if a.status != 3:
        return biz_error(40914, f"仅已放款订单可提前结清（当前 {a.status}）")

    today = business_time().date()
    q, unpaid_plans, next_plan = calculate_settlement(db, a, today)

    if req.confirm_amount != q["total_amount"]:
        return biz_error(40915, f"报价已变化，应结清 {q['total_amount']}，请刷新", 409)

    account = db.execute(select(TAccount).where(TAccount.user_id == a.user_id)).scalar_one()
    if account.balance < q["total_amount"]:
        return biz_error(40913, "账户余额不足")

    account.balance = q2(account.balance - q["total_amount"])
    account.version += 1

    order = TRepaymentOrder(
        repay_no=gen_no("RP"), application_id=app_id, user_id=a.user_id,
        amount=q["total_amount"], prepay_fee=q["prepay_fee"], repay_type=2, repay_time=business_time(),
    )
    db.add(order)
    db.flush()

    # 分摊到每个未结清计划
    for p in unpaid_plans:
        p_prin = q2(p.principal - p.paid_principal)
        p_int = q2(p.interest - p.paid_interest - p.waived_interest)
        p_pen = q2(p.penalty - p.paid_penalty)
        # 未到期期次的利息：已到期部分收现金，未到期部分记减免
        waived = Decimal("0.00")
        cash_int = p_int
        if p.due_date > today:
            # 这一期未到期，应收利息按当期日息算，其余减免
            # 简化：首期未到期只收 current_interest，其余 waived
            cash_int = q["current_interest"] if p == next_plan else Decimal("0.00")
            waived = q2(p_int - cash_int)
            p.waived_interest = q2(p.waived_interest + waived)
        db.add(TRepaymentRecord(
            order_id=order.id, plan_id=p.id, user_id=a.user_id,
            principal=p_prin, interest=cash_int, penalty=p_pen, waived_interest=waived,
        ))
        p.paid_principal = q2(p.paid_principal + p_prin)
        p.paid_interest = q2(p.paid_interest + cash_int)
        p.paid_penalty = q2(p.paid_penalty + p_pen)
        p.status = 2

    db.add(TAccountFlow(
        user_id=a.user_id, amount=-q["total_amount"], balance_after=account.balance,
        type=3, business_no=f"REPAY:{order.repay_no}", remark=f"提前结清 {a.apply_no}",
    ))

    a.status = 4
    a.finish_time = business_time()
    create_message(a.user_id, MESSAGE_REPAYMENT, "借款已结清", order.repay_no, db=db)

    result = ok({"repay_no": order.repay_no, **{k: f"{v:.2f}" for k, v in q.items()},
                 "balance_after": f"{account.balance:.2f}"})
    idem_save(db, actor, "SETTLE", idempotency_key, body_hash, order.id, result)
    db.commit()
    return result


# ---------------------------------------------------------------------------
# 管理端：逾期扫描与逾期列表
# ---------------------------------------------------------------------------
@router.post("/admin/scan-overdue")
def admin_scan_overdue(actor: User = Depends(require_admin), db: Session = Depends(get_write_db)):
    """定时任务调用：
    1) 扫描所有已放款申请，把过了 due_date 未结清的 plan 标记为逾期并补算罚息；
    2) 扫描所有待签约申请，sign_deadline 过期的置为已失效并释放额度。
    重跑安全：last_penalty_date 保证不重复计息。"""
    now = business_time()
    today = now.date()
    rows = overdue_plans(db, today)
    marked = 0
    for p, a in rows:
        marked += p.status != 3
        accrue_plan(p, a.penalty_daily_rate, today)
    pending_sign = db.scalars(
        select(TLoanApplication).where(TLoanApplication.status == 1,
                                       TLoanApplication.sign_deadline <= now)
    ).all()
    for a in pending_sign:
        a.status = 7
    db.commit()
    return ok({"scanned_applications": len({a.id for _, a in rows}), "marked_overdue_plans": marked,
               "expired_pending_sign": len(pending_sign),
               "business_date": today.isoformat()})


def overdue_plans(db: Session, today: date):
    return db.execute(select(TRepaymentPlan, TLoanApplication).join(TLoanApplication)
                      .where(TLoanApplication.status == 3, TRepaymentPlan.status != 2,
                             TRepaymentPlan.due_date < today)
                      .order_by(TRepaymentPlan.due_date)).all()


@router.get("/admin/overdue")
def admin_list_overdue(actor: User = Depends(require_admin), db: Session = Depends(get_db)):
    """逾期计划列表：借款人、申请号、期次、到期日、未还分项"""
    today = business_time().date()
    items = []
    for p, a in overdue_plans(db, today):
        accrue_plan(p, a.penalty_daily_rate, today)
        items.append({
            "plan_id": str(p.id),
            "application_id": str(p.application_id),
            "apply_no": a.apply_no,
            "user_id": str(p.user_id),
            "username": db.get(User, p.user_id).username,
            "term_no": p.period_no,
            "plan_status": "逾期",
            "due_date": p.due_date.isoformat(),
            "overdue_days": (today - p.due_date).days,
            "unpaid_principal": f"{q2(p.principal - p.paid_principal):.2f}",
            "unpaid_interest": f"{q2(p.interest - p.paid_interest - p.waived_interest):.2f}",
            "unpaid_penalty": f"{q2(p.penalty - p.paid_penalty):.2f}",
        })
    return ok(items)


@router.get("/admin/statistics")
def admin_statistics(actor: User = Depends(require_admin), db: Session = Depends(get_db)):
    lent = db.scalars(select(TLoanApplication).where(TLoanApplication.status.in_([3, 4]))).all()
    open_count = sum(a.status == 3 for a in lent)
    plans = db.scalars(select(TRepaymentPlan).where(TRepaymentPlan.status != 2)).all()
    now = business_time()
    overdue_rows = overdue_plans(db, now.date())
    for p, a in overdue_rows:
        accrue_plan(p, a.penalty_daily_rate, now.date())
    overdue = len({a.id for _, a in overdue_rows})
    outstanding = sum(p.principal - p.paid_principal + p.interest - p.paid_interest - p.waived_interest
                      + p.penalty - p.paid_penalty for p in plans)
    return ok({
        "lent_total": f"{sum(a.amount for a in lent):.2f}", "outstanding_total": f"{outstanding:.2f}",
        "overdue_loans": overdue, "open_lent_loans": open_count,
        "overdue_rate": f"{Decimal(100) * overdue / open_count if open_count else 0:.2f}",
        "user_count": db.scalar(select(func.count(User.id)).where(User.role == ROLE_BORROWER)),
        "statistics_time": now.replace(tzinfo=BUSINESS_TZ).isoformat(),
    })
