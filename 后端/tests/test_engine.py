from datetime import date
from decimal import Decimal

import pytest

from app.services.engine import generate_schedule


@pytest.mark.parametrize("repay_type", [1, 2, 3])
def test_month_end_uses_original_lend_day(repay_type):
    plans = generate_schedule(Decimal("1200.00"), Decimal("12"), 3, repay_type, date(2028, 1, 31))
    assert [plan.due_date for plan in plans] == [date(2028, 2, 29), date(2028, 3, 31), date(2028, 4, 30)]


@pytest.mark.parametrize("repay_type, annual_rate", [(1, "0"), (1, "12"), (2, "0"), (2, "12")])
def test_cent_rounding_never_pays_more_principal_than_owed(repay_type, annual_rate):
    total = Decimal("0.06")
    plans = generate_schedule(total, Decimal(annual_rate), 12, repay_type, date(2028, 1, 31))
    remaining = total
    for plan in plans:
        assert plan.remaining_principal == remaining
        assert 0 <= plan.principal <= remaining
        assert plan.interest >= 0
        remaining -= plan.principal
    assert remaining == 0
