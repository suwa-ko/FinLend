"""贷款产品表。

大白话：这就是「平台上能借的几种贷款」，比如「校园小额贷 90 天」「应急周转 30 天」。

【重要】金额和利率为什么都用整数存？
    因为浮点数（float）存不准。
        0.1 + 0.2 == 0.3   ->  False，实际是 0.30000000000000004
    金额一累加就漂移，一分钱对不上，账就永远做不平。
    所以金融系统的规矩是：金额用「分」存整数，利率用「基点」存整数，
    显示的时候前端再除以 100。

    1 元 = 100 分          ->  100.50 元 存 10050
    1 基点 = 0.01%         ->  12.34%   存 1234
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LoanProduct(Base):
    __tablename__ = "loan_products"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 产品名，例如「校园小额贷」
    name: Mapped[str] = mapped_column(String(50), nullable=False)

    # 年化利率，单位「基点」。12.34% 存 1234
    annual_rate_bp: Mapped[int] = mapped_column(Integer, nullable=False)

    # 可借额度区间，单位「分」。100 元存 10000
    min_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    max_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    # 借款期限，单位「天」
    term_days: Mapped[int] = mapped_column(Integer, nullable=False)
    min_term: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    repay_type: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    penalty_daily_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), server_default=text("0.0500"))
    prepay_fee_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), server_default=text("0.0000"))

    @property
    def max_term(self) -> int:
        return (self.term_days + 29) // 30

    @property
    def annual_rate_min(self) -> Decimal:
        return Decimal(self.annual_rate_bp) / 100

    @property
    def min_amount(self) -> Decimal:
        return Decimal(self.min_amount_cents) / 100

    @property
    def max_amount(self) -> Decimal:
        return Decimal(self.max_amount_cents) / 100

    # 产品说明，可空
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # 是否上架。下架不删数据，只把它设成 False
    # （因为以后借款申请会引用产品 id，删了数据那些历史记录就查不到产品名了）
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return f"<LoanProduct id={self.id} name={self.name!r} rate={self.annual_rate_bp}bp>"
