"""
借贷计算引擎，负责还款计划、逾期罚息和提前结清金额的计算。
- 利率为百分数：annual_rate=12.0000 表示 12%
- 还款方式：1 等额本息 / 2 等额本金 / 3 先息后本
- 所有金额 Decimal，分日舍入
- 验算基准：P=12000, annual_rate=12.0000, n=12
    等额本息：前11期 1066.19，末期 1066.14，总利息 794.23
    等额本金：每期本金 1000，首期利息 120，末期 10，总利息 780
    先息后本：每期利息 120，总利息 1440
"""
from decimal import Decimal, ROUND_HALF_UP, getcontext
from dataclasses import dataclass
from datetime import date
from typing import List, Optional

getcontext().prec = 28
CENT = Decimal("0.01")


def q2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class PlanItem:
    period_no: int
    due_date: date
    principal: Decimal       # 当期应还本金（原始计划，不被覆盖）
    interest: Decimal        # 当期应还利息（原始计划）
    remaining_principal: Decimal  # 本期期初剩余本金（用于罚息/日息）


def add_months(d: date, months: int) -> date:
    """首期到期日=放款日+1月；目标月无该日取月末（如1/31放款→2月末→3/31）"""
    import calendar
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last_day))


def generate_schedule(
    principal: Decimal,       # P
    annual_rate: Decimal,     # 百分数，12.0000=12%
    months: int,
    repay_type: int,          # 1/2/3
    start_date: date,
) -> List[PlanItem]:
    P = Decimal(str(principal))
    annual = Decimal(str(annual_rate))
    monthly_r = annual / Decimal(100) / Decimal(12)  # 月利率

    items: List[PlanItem] = []
    rem = P

    if repay_type == 1:
        # 等额本息
        if monthly_r == 0:
            monthly_pay = q2(P / months)
        else:
            factor = (1 + monthly_r) ** months
            monthly_pay = q2(P * monthly_r * factor / (factor - 1))
        for i in range(1, months + 1):
            interest = q2(rem * monthly_r)
            prin = min(monthly_pay - interest, rem) if i < months else rem
            items.append(PlanItem(i, add_months(start_date, i), prin, interest, rem))
            rem -= prin
        return items

    elif repay_type == 2:
        # 等额本金
        prin_each = q2(P / months)
        for i in range(1, months + 1):
            prin = min(prin_each, rem) if i < months else rem
            interest = q2(rem * monthly_r)
            items.append(PlanItem(i, add_months(start_date, i), prin, interest, rem))
            rem -= prin
        return items

    elif repay_type == 3:
        # 先息后本
        interest_each = q2(P * monthly_r)
        for i in range(1, months + 1):
            if i < months:
                items.append(PlanItem(i, add_months(start_date, i), Decimal("0.00"), interest_each, P))
            else:
                items.append(PlanItem(i, add_months(start_date, i), q2(P), interest_each, P))
        return items
    else:
        raise ValueError(f"unknown repay_type {repay_type}")


def daily_penalty(unpaid_principal: Decimal, penalty_daily_rate: Decimal) -> Decimal:
    """日罚息 = round_half_up(未还本金 × penalty_daily_rate / 100, 2)
    penalty_daily_rate 是百分数，例如 0.0500 表示 0.05%/天（万分之五）"""
    return q2(Decimal(str(unpaid_principal)) * Decimal(str(penalty_daily_rate)) / Decimal(100))


def accrue_penalty(
    unpaid_principal: Decimal,
    penalty_daily_rate: Decimal,
    last_penalty_date: date,
    today: date,
) -> tuple[Decimal, date]:
    """补算 (last_penalty_date, today] 的罚息，分日舍入。返回(新增罚息, 新last_penalty_date)"""
    days = (today - last_penalty_date).days
    if days <= 0:
        return Decimal("0.00"), last_penalty_date
    return daily_penalty(unpaid_principal, penalty_daily_rate) * days, today


def settle_quote(
    principal: Decimal,            # 全部未还本金
    due_interest: Decimal,         # 已到期(含当日)计划的未还利息
    due_penalty: Decimal,          # 已到期计划的未还罚息
    next_period_begin_rem: Decimal,# 下一笔未到期计划的期初剩余本金
    next_period_rate: Decimal,     # 年利率百分数
    days_elapsed_in_next: int,     # 从上期到期日(首期为放款日)到今天经过的天数
    next_period_planned_interest: Decimal,  # 下一期未付计划利息
    prepay_fee_rate: Decimal,      # 提前还款违约金率百分数
    already_at_last_due: bool = False,
) -> dict:
    """提前结清报价（§6.3）"""
    current_interest = Decimal("0.00")
    if not already_at_last_due and next_period_begin_rem > 0 and days_elapsed_in_next > 0:
        raw = next_period_begin_rem * next_period_rate / Decimal(100) / Decimal(365) * Decimal(days_elapsed_in_next)
        current_interest = q2(min(raw, next_period_planned_interest))
    prepay_fee = q2(principal * prepay_fee_rate / Decimal(100)) if not already_at_last_due else Decimal("0.00")
    total = q2(principal + due_interest + due_penalty + current_interest + prepay_fee)
    return {
        "principal": q2(principal),
        "due_interest": q2(due_interest),
        "penalty": q2(due_penalty),
        "current_interest": current_interest,
        "prepay_fee": prepay_fee,
        "total_amount": total,
    }


# ---------------------------------------------------------------------------
# 验算
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    P = Decimal("12000")
    rate = Decimal("12.0000")
    n = 12
    start = date(2026, 1, 1)

    print("=== 等额本息（期望：前11期1066.19，末期1066.14，总息794.23）===")
    s1 = generate_schedule(P, rate, n, 1, start)
    tot = Decimal("0")
    for it in s1:
        print(f"  第{it.period_no:>2}期 {it.due_date} 本金{it.principal:>8} 利息{it.interest:>8} 月还{q2(it.principal+it.interest):>8} 期初余{it.remaining_principal:>8}")
        tot += it.principal + it.interest
    print(f"  总还款 {q2(tot)}  总利息 {q2(tot-P)}")

    print("\n=== 等额本金（期望：每期本金1000，首期息120，末期息10，总息780）===")
    s2 = generate_schedule(P, rate, n, 2, start)
    tot2 = Decimal("0")
    for it in s2:
        print(f"  第{it.period_no:>2}期 {it.due_date} 本金{it.principal:>8} 利息{it.interest:>8}")
        tot2 += it.principal + it.interest
    print(f"  总还款 {q2(tot2)}  总利息 {q2(tot2-P)}")

    print("\n=== 先息后本（期望：每期息120，总息1440）===")
    s3 = generate_schedule(P, rate, n, 3, start)
    tot3 = Decimal("0")
    for it in s3:
        print(f"  第{it.period_no:>2}期 {it.due_date} 本金{it.principal:>8} 利息{it.interest:>8}")
        tot3 += it.principal + it.interest
    print(f"  总还款 {q2(tot3)}  总利息 {q2(tot3-P)}")

    print("\n=== 罚息示例（未还本金1000，日利率0.0500%，3天=1.50）===")
    acc, d = accrue_penalty(Decimal("1000"), Decimal("0.0500"), date(2026,1,1), date(2026,1,4))
    print(f"  3天罚息 = {acc}")

    print("\n=== 提前结清示例（12000，年利率12%，2026-01-01放款，2026-01-11结清，费率0，期望12039.45）===")
    q = settle_quote(
        principal=Decimal("12000"), due_interest=Decimal("0"), due_penalty=Decimal("0"),
        next_period_begin_rem=Decimal("12000"), next_period_rate=Decimal("12.0000"),
        days_elapsed_in_next=10, next_period_planned_interest=Decimal("120.00"),
        prepay_fee_rate=Decimal("0.0000"),
    )
    for k, v in q.items():
        print(f"  {k}: {v}")
