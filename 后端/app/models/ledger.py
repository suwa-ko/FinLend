from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TAccount(Base):
    __tablename__ = "t_account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), unique=True)
    __table_args__ = (CheckConstraint("balance >= 0", name="ck_account_balance"),)

    balance: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    version: Mapped[int] = mapped_column(Integer, default=0)


class TLoanApplication(Base):
    __tablename__ = "t_loan_application"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    apply_no: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    product_id: Mapped[int] = mapped_column(Integer, ForeignKey("loan_products.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    term: Mapped[int] = mapped_column(Integer)
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    penalty_daily_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    prepay_fee_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    repay_type: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[int] = mapped_column(Integer, default=0)
    # 0待审核 1待签约 2待放款 3已放款 4已结清 5已拒绝 6已撤销 7已失效
    auditor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    audit_opinion: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    audit_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    sign_deadline: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    lend_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finish_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    version: Mapped[int] = mapped_column(Integer, default=0)


class TRepaymentPlan(Base):
    __tablename__ = "t_repayment_plan"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(Integer, ForeignKey("t_loan_application.id"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    period_no: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    principal: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    interest: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    paid_principal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    paid_interest: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    paid_penalty: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    penalty: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    waived_interest: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    last_penalty_date: Mapped[date] = mapped_column(Date)
    status: Mapped[int] = mapped_column(Integer, default=0)  # 0未还 1部分 2已还 3逾期
    __table_args__ = (UniqueConstraint("application_id", "period_no", name="uq_plan_app_period"),)


class TRepaymentOrder(Base):
    __tablename__ = "t_repayment_order"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    repay_no: Mapped[str] = mapped_column(String(32), unique=True)
    application_id: Mapped[int] = mapped_column(Integer, ForeignKey("t_loan_application.id"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    prepay_fee: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    repay_type: Mapped[int] = mapped_column(Integer)  # 1按期 2提前结清 3逾期补缴
    repay_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class TRepaymentRecord(Base):
    __tablename__ = "t_repayment_record"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("t_repayment_order.id"))
    plan_id: Mapped[int] = mapped_column(Integer, ForeignKey("t_repayment_plan.id"))
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    principal: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    interest: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    penalty: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    waived_interest: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal("0.00"))
    __table_args__ = (UniqueConstraint("order_id", "plan_id", name="uq_record_order_plan"),)


class TAccountFlow(Base):
    __tablename__ = "t_account_flow"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))  # 正入账 负出账
    balance_after: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    type: Mapped[int] = mapped_column(Integer)  # 1充值 2放款 3还款
    business_no: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    remark: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)


class TBusinessRequest(Base):
    __tablename__ = "t_business_request"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_type: Mapped[str] = mapped_column(String(10))
    actor_id: Mapped[int] = mapped_column(Integer)
    operation: Mapped[str] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_json: Mapped[str] = mapped_column(Text)
    http_status: Mapped[int] = mapped_column(Integer, default=200)
    __table_args__ = (
        UniqueConstraint("actor_type", "actor_id", "operation", "idempotency_key", name="uq_idem"),
    )
