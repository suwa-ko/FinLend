"""用户资料 / 模拟实名 的数据格式。

这里有两个「守门员」特别值得看：
1. ProfileUpdate 里的 phone 用正则限制格式，乱写的手机号根本进不来。
2. VerifyRequest 里的证件号校验会【拒绝真实身份证格式】，
   这是本项目「禁止真实身份证」这条底线的代码实现。
"""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# 真实身份证号的格式：17 位数字 + 1 位数字或 X
# 我们用这个正则去【拦截】它，而不是去校验它
REAL_ID_CARD_PATTERN = re.compile(r"^\d{17}[\dXx]$")

# 测试证件号允许的字符：字母、数字、减号
FAKE_ID_ALLOWED_PATTERN = re.compile(r"^[A-Za-z0-9\-]+$")


class ProfileUpdate(BaseModel):
    """修改资料时传的字段。两个都是可选的，传哪个改哪个。"""

    nickname: str | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="昵称，1~20 个字",
        examples=["小张"],
    )
    phone: str | None = Field(
        default=None,
        pattern=r"^1[3-9]\d{9}$",
        description="模拟手机号，11 位数字，1 开头。传 null 表示解绑",
        examples=["13800000000"],
    )


class VerifyRequest(BaseModel):
    """提交模拟实名。"""

    real_name: str = Field(
        min_length=2,
        max_length=20,
        description="模拟姓名（请用「张三」这类测试姓名，不要填真实姓名）",
        examples=["张三"],
    )
    fake_id_card: str = Field(
        min_length=6,
        max_length=32,
        description="测试证件号，例如 TEST-0001（系统只保留后 4 位，且不接受真实身份证格式）",
        examples=["TEST-0001-5678"],
    )

    @field_validator("fake_id_card")
    @classmethod
    def must_not_be_a_real_id_card(cls, value: str) -> str:
        # 第一道关：如果长得像真实身份证号，直接拒绝
        if REAL_ID_CARD_PATTERN.match(value):
            raise ValueError(
                "这串号码看起来是真实身份证号格式。本演示项目不接受真实证件号，"
                "请填写测试号码，例如 TEST-0001"
            )

        # 第二道关：只允许字母、数字、减号
        if not FAKE_ID_ALLOWED_PATTERN.match(value):
            raise ValueError("测试证件号只能包含字母、数字和减号，例如 TEST-0001")

        return value


class ProfileOut(BaseModel):
    """返回给前端的资料。注意：只有 id_card_masked，永远没有完整证件号。"""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    nickname: str | None
    avatar_url: str | None
    phone: str | None
    real_name: str | None
    id_card_masked: str | None
    verify_status: str
    verified_at: datetime | None
    updated_at: datetime
