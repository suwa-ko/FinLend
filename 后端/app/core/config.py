"""全局配置。

大白话：项目里所有「可以改的数字和小纸条」都集中放在这一个文件里，
比如数据库存哪个文件、令牌多久过期。以后要调整，只改这里，别的地方都从这里 import。
"""

import os
from pathlib import Path

# 项目根目录。
# 本文件的位置是 项目根/app/core/config.py，
# 所以往上数三层（parent 三次）就是项目根目录。
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# 数据库地址。默认用项目根目录下的 loan.db。
# SQLite 的「数据库」其实就是电脑上的一个文件，不用装数据库服务，特别适合课程作业。
# 如果哪天想换成别的数据库，设一个环境变量 DATABASE_URL 就行，代码不用动。
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'loan.db'}")

# JWT 签名用的密钥。
# 这个密钥用来给令牌「盖章」，别人改了令牌内容就对不上章，系统就不认。
# 课程 demo 里先用默认值，但正式项目绝对不能写死在代码里，要放进环境变量。
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-secret-please-change-in-real-project")
JWT_ALGORITHM = "HS256"

# 访问令牌有效期：120 分钟。
# 续期令牌有效期：7 天（第 3 步做「会话续期」时才会真正用上）。
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "120"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

# 测试图片上传保存的文件夹
UPLOAD_DIR = BASE_DIR / "uploads"

# 头像最多 2MB。超过直接拒绝（只读 2MB+1 个字节就能判断，不会把 1GB 的文件读进内存）
MAX_AVATAR_BYTES = 2 * 1024 * 1024

# 只接受这三种图片格式
ALLOWED_IMAGE_TYPES = ("jpg", "png", "webp")

# 允许哪些前端地址来调我们的接口（跨域设置）。
# 前端同学可能跑在 http://localhost:5173 或者直接 file:// 打开页面，
# 课程演示阶段先全部放开，省掉一堆跨域报错。
# 注意：我们用的是 JWT 放在请求头里传，不靠 cookie，所以不需要开 credentials。
CORS_ORIGINS = ["*"]

SMS_MODE = os.getenv("FINLEND_SMS_MODE", "disabled")
SMS_SIGN_NAME = os.getenv("FINLEND_SMS_SIGN_NAME", "")
SMS_TEMPLATE_CODE = os.getenv("FINLEND_SMS_TEMPLATE_CODE", "100001")
SMS_ACCESS_KEY_ID = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_ID", "")
SMS_ACCESS_KEY_SECRET = os.getenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET", "")
