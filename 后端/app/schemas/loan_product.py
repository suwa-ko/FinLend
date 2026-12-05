"""贷款产品的数据格式。

三个格式：
    LoanProductCreate  管理端新建产品时传什么
    LoanProductUpdate  管理端修改产品时传什么（全部可选）
    LoanProductOut     返回给前端什么

注意字段名后面都带单位（_cents / _bp），这是故意的：
    看过太多 bug 是因为「这个数是元还是分」搞混了。
    名字里写清单位，调用的人一眼就知道该传什么。

顺便记住换算：
    1 元 = 100 分        -> 100.50 元 = 10050 分
    1 基点 = 0.01%       -> 12.34%  = 1234 基点
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 额度上限：100 万元 = 100_000_000 分
MAX_LIMIT_CENTS = 100_000_000
# 最小额度：1 元 = 100 分
MIN_LIMIT_CENTS = 100


class LoanProductBase(BaseModel):
    """新建和修改共用的字段定义。"""

    name: str = Field(
        min_length=2,
        max_length=50,
        description="产品名，2~50 个字",
        examples=["校园小额贷"],
    )
    annual_rate_bp: int = Field(
        ge=1,
        le=10_000,
        description="年化利率，单位基点（1 基点 = 0.01%），最大 10000 即 100%",
        examples=[1200],
    )
    min_amount_cents: int = Field(
        ge=MIN_LIMIT_CENTS,
        le=MAX_LIMIT_CENTS,
        description="最小可借金额，单位分（1 元 = 100 分）",
        examples=[10000],
    )
    max_amount_cents: int = Field(
        ge=MIN_LIMIT_CENTS,
        le=MAX_LIMIT_CENTS,
        description="最大可借金额，单位分",
        examples=[500000],
    )
    term_days: int = Field(
        ge=1,
        le=3650,
        description="借款期限，单位天，1~3650",
        examples=[90],
    )
    description: str | None = Field(
        default=None,
        max_length=255,
        description="产品说明，可空",
        examples=["面向在校学生的测试产品，纯演示用"],
    )


class LoanProductCreate(LoanProductBase):
    """管理端新建产品。"""

    @model_validator(mode="after")
    def check_amount_range(self):
        # 跨字段校验：上限不能比下限还小。
        # 这种「两个字段之间的关系」用 model_validator，单个字段的用 field_validator
        if self.max_amount_cents < self.min_amount_cents:
            raise ValueError("最大可借额度不能小于最小可借额度")
        return self


class LoanProductUpdate(BaseModel):
    """管理端修改产品。所有字段都可选，传哪个改哪个。"""

    name: str | None = Field(default=None, min_length=2, max_length=50)
    annual_rate_bp: int | None = Field(default=None, ge=1, le=10_000)
    min_amount_cents: int | None = Field(
        default=None, ge=MIN_LIMIT_CENTS, le=MAX_LIMIT_CENTS
    )
    max_amount_cents: int | None = Field(
        default=None, ge=MIN_LIMIT_CENTS, le=MAX_LIMIT_CENTS
    )
    term_days: int | None = Field(default=None, ge=1, le=3650)
    description: str | None = Field(default=None, max_length=255)
    # 上架 / 下架也可以直接改这个字段
    is_active: bool | None = Field(default=None, description="true 上架，false 下架")


class LoanProductOut(BaseModel):
    """返回给前端的产品。注意单位：金额是分，利率是基点。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    annual_rate_bp: int
    min_amount_cents: int
    max_amount_cents: int
    term_days: int
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
