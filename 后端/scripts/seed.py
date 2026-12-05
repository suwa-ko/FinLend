"""一键生成演示用的假数据。

用法（在项目目录下）：

    python -m scripts.seed

【重要声明】
    这个脚本造出来的用户名、姓名、手机号、证件号【全是编的】，
    不是任何真实的人或证件信息。仅供课程演示。

这个脚本可以重复执行（幂等）：
    已经存在的用户 / 产品 / 黑名单 / 消息 / 评分都会跳过，
    既不报错，也不会重复插入。
    第二次执行你应该看到一堆「跳过」，这就是幂等在起作用。

想从头来过（会丢失你自己注册的账号）：

    Remove-Item loan.db
    alembic upgrade head
    python -m scripts.seed
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.roles import ROLE_ADMIN, ROLE_BORROWER
from app.core.security import hash_password
from app.models.blacklist import BlacklistEntry
from app.models.credit_score import CreditScore
from app.models.ledger import TAccount, TAccountFlow
from app.models.loan_product import LoanProduct
from app.models.message import Message
from app.models.user import User
from app.models.user_profile import VERIFY_UNVERIFIED, VERIFY_VERIFIED, UserProfile
from app.services.blacklist import add_to_blacklist, get_active_entry
from app.services.credit import recalculate_credit_score
from app.services.message import MESSAGE_SYSTEM, create_message

# 所有演示账号的密码都一样，方便现场演示
SEED_PASSWORD = "123456"

# 管理员账号
ADMIN = {"username": "admin", "nickname": "系统管理员"}

# 借款人账号（注意：用户名只能用字母数字下划线，所以是 stu001 这种）
USERS = [
    {
        "username": "stu001",
        "nickname": "张三",
        "phone": "13900000001",
        "real_name": "张三",
        "verified": True,
    },
    {
        "username": "stu002",
        "nickname": "李四",
        "phone": "13900000002",
        "real_name": "李四",
        "verified": True,
    },
    {
        "username": "stu003",
        "nickname": "王五",
        "phone": "13900000003",
        "real_name": None,
        "verified": False,
    },
    {
        "username": "stu004",
        "nickname": "赵六",
        "phone": "13900000004",
        "real_name": None,
        "verified": False,
    },
    {
        "username": "stu005",
        "nickname": "孙七",
        "phone": "13900000005",
        "real_name": "孙七",
        "verified": True,
        "blacklisted": "模拟逾期未还，多次催收未响应",
    },
]

# 贷款产品（金额单位：分；利率单位：基点，1 基点 = 0.01%）
PRODUCTS = [
    {
        "name": "校园小额贷",
        "annual_rate_bp": 800,  # 8%
        "min_amount_cents": 10000,  # 100 元
        "max_amount_cents": 300000,  # 3000 元
        "term_days": 90,
        "description": "面向在校学生的小额短期周转，纯演示产品",
    },
    {
        "name": "应急周转金",
        "annual_rate_bp": 1200,  # 12%
        "min_amount_cents": 50000,  # 500 元
        "max_amount_cents": 1000000,  # 10000 元
        "term_days": 30,
        "description": "短期应急，最快当天到账（模拟）",
    },
    {
        "name": "学习设备分期",
        "annual_rate_bp": 960,  # 9.6%
        "min_amount_cents": 100000,  # 1000 元
        "max_amount_cents": 800000,  # 8000 元
        "term_days": 180,
        "description": "买电脑、平板等学习设备的分期方案（模拟）",
    },
    {
        "name": "生活费短期借款",
        "annual_rate_bp": 1500,  # 15%
        "min_amount_cents": 20000,  # 200 元
        "max_amount_cents": 200000,  # 2000 元
        "term_days": 60,
        "description": "月末生活费紧张时的短期周转（模拟）",
    },
    {
        "name": "毕业季专项贷",
        "annual_rate_bp": 680,  # 6.8%
        "min_amount_cents": 200000,
        "max_amount_cents": 2000000,  # 20000 元
        "term_days": 365,
        "description": "毕业求职、租房等场景的长期产品（模拟）",
    },
]

# 统计用
stats = {"created": 0, "skipped": 0}


def _count(created: bool) -> None:
    stats["created" if created else "skipped"] += 1


def ensure_user(db, username: str, nickname: str, role: str) -> tuple[User, bool]:
    """用户不存在就创建，存在就跳过。返回 (用户对象, 是否新建)。"""
    user = db.scalar(select(User).where(User.username == username))
    created = False

    if user is None:
        user = User(
            username=username,
            password_hash=hash_password(SEED_PASSWORD),
            role=role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        created = True
    elif user.role != role:
        # 已存在但角色不对（比如 admin 曾经被改成 borrower），顺手纠正
        user.role = role
        db.commit()

    if created:
        print(f"  + 用户 {username}（{role}）")
    else:
        print(f"  = 用户 {username} 已存在，跳过")
    _count(created)
    return user, created


def ensure_profile(db, user: User, spec: dict) -> None:
    """补全资料：昵称、手机号、（可选）模拟实名信息。"""
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is None:
        profile = UserProfile(user_id=user.id, verify_status=VERIFY_UNVERIFIED)
        db.add(profile)

    if profile.nickname is None and spec.get("nickname"):
        profile.nickname = spec["nickname"]

    if profile.phone is None and spec.get("phone"):
        wanted = spec["phone"]
        # 手机号在数据库里有唯一约束。如果这个号已经被别的账号（比如你手动注册的）
        # 绑走了，就跳过绑定，不要直接崩掉——毕竟 seed 是"补数据"，不是"抢数据"。
        taken = db.scalar(
            select(UserProfile).where(
                UserProfile.phone == wanted,
                UserProfile.user_id != user.id,
            )
        )
        if taken is None:
            profile.phone = wanted
        else:
            print(f"    ! 手机号 {wanted} 已被别的账号占用，跳过绑定（{user.username}）")

    # 只有标记了 verified 的才补实名信息
    if spec.get("verified") and profile.verify_status != VERIFY_VERIFIED:
        profile.real_name = spec.get("real_name") or spec.get("nickname")
        # 仍然只存后 4 位，和身份证件号的规矩保持一致
        profile.id_card_masked = "****" + str(spec.get("phone", "0000"))[-4:]
        profile.verify_status = VERIFY_VERIFIED
        profile.verified_at = datetime.now(timezone.utc)

    db.commit()


def ensure_product(db, spec: dict) -> None:
    """产品按名字查重；不存在才建。"""
    product = db.scalar(select(LoanProduct).where(LoanProduct.name == spec["name"]))
    if product is not None:
        print(f"  = 产品《{spec['name']}》已存在，跳过")
        _count(False)
        return

    db.add(LoanProduct(**spec))
    db.commit()
    print(f"  + 产品《{spec['name']}》")
    _count(True)


def ensure_blacklist(db, user: User, reason: str, operator_id: int) -> None:
    if get_active_entry(db, user.id) is not None:
        print(f"  = {user.username} 已在黑名单里，跳过")
        _count(False)
        return

    add_to_blacklist(db, user_id=user.id, reason=reason, operator_id=operator_id)
    db.commit()
    print(f"  + 把 {user.username} 加入黑名单：{reason}")
    _count(True)


def ensure_welcome_message(db, user: User) -> None:
    """每个用户第一次 seed 时收到一条欢迎消息。"""
    exists = db.scalar(select(Message).where(Message.user_id == user.id).limit(1))
    if exists is not None:
        _count(False)
        return

    create_message(
        user.id,
        MESSAGE_SYSTEM,
        "欢迎使用模拟借贷平台",
        f"你好 {user.username}！这是一个课程设计演示环境，所有数据均为模拟，不涉及真实资金。",
        db=db,
    )
    _count(True)


def ensure_credit_score(db, user: User) -> None:
    exists = db.scalar(
        select(CreditScore).where(CreditScore.user_id == user.id).limit(1)
    )
    if exists is not None:
        _count(False)
        return
    recalculate_credit_score(user.id, db=db)
    _count(True)


def ensure_demo_balance(db, user: User) -> None:
    if db.scalar(select(TAccount.id).where(TAccount.user_id == user.id)) is None:
        opening = Decimal("5000.00")
        db.add(TAccount(user_id=user.id, balance=opening))
        db.add(TAccountFlow(user_id=user.id, type=1, amount=opening, balance_after=opening,
                            business_no=f"INIT:{user.id}", remark="演示期初余额"))
        db.commit()


def main() -> int:
    print("=" * 60)
    print("生成演示数据（所有内容均为虚构，仅用于课程演示）")
    print("=" * 60)

    with SessionLocal() as db:
        # ---------- 1. 管理员 ----------
        print("\n[1/6] 管理员账号")
        admin, _ = ensure_user(db, ADMIN["username"], ADMIN["nickname"], ROLE_ADMIN)

        # ---------- 2. 借款人 ----------
        print("\n[2/6] 借款人账号")
        borrower_users = []
        for spec in USERS:
            user, _ = ensure_user(db, spec["username"], spec["nickname"], ROLE_BORROWER)
            ensure_profile(db, user, spec)
            if user.username == "stu001":
                ensure_demo_balance(db, user)
            borrower_users.append((user, spec))

        # ---------- 3. 贷款产品 ----------
        print("\n[3/6] 贷款产品")
        for spec in PRODUCTS:
            ensure_product(db, spec)

        # ---------- 4. 黑名单 ----------
        print("\n[4/6] 黑名单")
        for user, spec in borrower_users:
            if spec.get("blacklisted"):
                ensure_blacklist(db, user, spec["blacklisted"], admin.id)

        # ---------- 5. 站内消息 ----------
        print("\n[5/6] 站内消息")
        for user, _ in borrower_users:
            ensure_welcome_message(db, user)

        # ---------- 6. 信用评分 ----------
        print("\n[6/6] 模拟信用评分")
        for user, _ in borrower_users:
            ensure_credit_score(db, user)

    # ---------- 汇总 ----------
    print("\n" + "=" * 60)
    print(f"完成：新建 {stats['created']} 项，跳过 {stats['skipped']} 项（已存在的）")
    print("=" * 60)
    print("\n演示账号（密码统一是 123456）：")
    print(f"  {ADMIN['username']:<8} 管理员   {ADMIN['nickname']}")
    for spec in USERS:
        flag = "（已拉黑）" if spec.get("blacklisted") else ""
        print(f"  {spec['username']:<8} 借款人   {spec['nickname']}{flag}")
    print("\n下一步：")
    print("  python -m uvicorn app.main:app --reload")
    print("  浏览器打开 http://127.0.0.1:8000/docs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
