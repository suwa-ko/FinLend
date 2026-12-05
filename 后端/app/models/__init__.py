"""所有「数据表」的模型都放在这个文件夹里。

为什么单独一个文件：Alembic（数据库迁移工具）要生成迁移脚本时，
得先知道项目里到底有哪些表。它是靠 import 这个包来「看见」所有模型的，
所以以后每新增一个模型文件，都要在这里补一行 import。
"""

from app.models.blacklist import BlacklistEntry  # noqa: F401  黑名单表
from app.models.credit_score import CreditScore  # noqa: F401  模拟信用评分记录
from app.models.loan_product import LoanProduct  # noqa: F401  贷款产品表
from app.models.message import Message  # noqa: F401  站内消息表
from app.models.refresh_token import RefreshToken  # noqa: F401  续期令牌记录表
from app.models.user import User  # noqa: F401  用户表
from app.models.user_profile import UserProfile  # noqa: F401  用户资料表（含模拟实名）
from app.models import ledger  # noqa: F401  注册账务表供迁移读取
from app.models import web  # noqa: F401  注册 Web 资料模型

__all__ = [
    "User",
    "RefreshToken",
    "UserProfile",
    "LoanProduct",
    "BlacklistEntry",
    "Message",
    "CreditScore",
]
