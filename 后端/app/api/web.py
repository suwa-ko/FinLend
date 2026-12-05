"""Web 客户端使用的基础接口。认证和资料操作复用现有服务。"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import admin_blacklist, auth, messages, users
from app.api.deps import get_current_user, require_admin
from app.api.ledger import occupied_principal, ok
from app.core.database import get_db, get_write_db
from app.core.images import detect_image_type
from app.core.roles import ROLE_ADMIN, ROLE_BORROWER
from app.models.loan_product import LoanProduct
from app.models.message import Message
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.models.user_profile import UserProfile, VERIFY_VERIFIED
from app.models.web import IdentityFile, SimulatedCard
from app.schemas.blacklist import BlacklistCreate
from app.schemas.profile import ProfileUpdate, VerifyRequest
from app.schemas.user import LoginRequest, RefreshTokenIn, RegisterRequest
from app.services import slider, sms
from app.services.blacklist import is_blacklisted

router = APIRouter(prefix="/api/v1", tags=["Web 基础功能"])
BORROWER = Depends(get_current_user)
ADMIN = Depends(require_admin)
READ = Depends(get_db)
WRITE = Depends(get_write_db)


class Phone(BaseModel):
    phone: str = Field(pattern=r"^1[3-9][0-9]{9}$")


class Signup(RegisterRequest, Phone):
    code: str = Field(pattern=r"^[0-9]{6}$")


class SignupCode(Phone):
    challenge_id: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")
    offset: int = Field(strict=True, ge=0, le=slider.WIDTH - slider.PIECE)


@router.post("/auth/captcha")
def issue_signup_captcha(payload: Phone, request: Request):
    sms.require_available()
    return ok(slider.issue(payload.phone, request.client.host if request.client else "unknown"))


@router.post("/auth/code")
def send_signup_code(payload: SignupCode, request: Request):
    slider.consume(payload.phone, payload.challenge_id, payload.offset)
    return ok(sms.send_code(payload.phone, request.client.host if request.client else "unknown"))


def verify_signup(payload: Signup) -> Signup:
    sms.verify_code(payload.phone, payload.code)
    return payload


@router.post("/auth/register", status_code=201)
def register(payload: Signup = Depends(verify_signup), db: Session = WRITE):
    if db.scalar(select(UserProfile.id).where(UserProfile.phone == payload.phone)):
        raise HTTPException(409, "手机号已被使用")
    user = auth.add_user(db, payload)
    db.add(UserProfile(user_id=user.id, phone=payload.phone))
    db.commit()
    return ok({"user_id": str(user.id), "username": user.username})


def role_login(payload: LoginRequest, db: Session, role: str):
    user = auth.authenticate(db, payload)
    if user.role != role:
        raise HTTPException(403, "请使用对应的登录入口")
    return ok(auth._issue_tokens(db, user).model_dump(mode="json"))


@router.post("/auth/login")
def borrower_login(payload: LoginRequest, db: Session = WRITE):
    return role_login(payload, db, ROLE_BORROWER)


@router.post("/admin/auth/login")
def admin_login(payload: LoginRequest, db: Session = WRITE):
    return role_login(payload, db, ROLE_ADMIN)


@router.post("/auth/refresh")
def refresh(payload: RefreshTokenIn, db: Session = WRITE):
    return ok(auth.refresh_session(payload, db).model_dump(mode="json"))


@router.post("/auth/logout")
def logout(payload: RefreshTokenIn, db: Session = WRITE):
    auth.logout(payload, db)
    return ok(None)


def profile_view(user: User, profile: UserProfile | None):
    return {
        "user_id": str(user.id), "username": user.username,
        "display_name": profile.nickname if profile else None,
        "phone": profile.phone if profile else None,
        "verified": bool(profile and profile.verify_status == VERIFY_VERIFIED),
        "real_name": profile.real_name if profile else None,
        "id_card_masked": profile.id_card_masked if profile else None,
        "credit_line": f"{user.credit_line:.2f}", "frozen": not user.is_active,
    }


@router.get("/users/me")
def me(user: User = BORROWER, db: Session = READ):
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    return ok(profile_view(user, profile))


class DisplayName(BaseModel):
    display_name: str = Field(min_length=1, max_length=20)


@router.patch("/users/me")
def update_profile(payload: DisplayName, user: User = BORROWER, db: Session = WRITE):
    profile = users.update_my_profile(ProfileUpdate(nickname=payload.display_name), user, db)
    return ok(profile_view(user, profile))


@router.post("/files", status_code=201)
def upload_file(file: UploadFile = File(), user: User = BORROWER, db: Session = READ):
    content = file.file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "图片不能超过 5 MiB")
    image_type = detect_image_type(content)
    if image_type not in {"jpg", "png"}:
        raise HTTPException(415, "仅支持 JPEG 或 PNG 测试图片")
    mime = "image/jpeg" if image_type == "jpg" else "image/png"
    item = IdentityFile(user_id=user.id, name=(file.filename or "测试图片")[:255], mime=mime, content=content)
    db.add(item)
    db.commit()
    return ok({"file_id": str(item.id), "name": item.name})


def owned_file(db, file_id, user):
    item = db.get(IdentityFile, file_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(404, "附件不存在")
    return item


@router.get("/files/{file_id}")
def read_file(file_id: int, user: User = BORROWER, db: Session = READ):
    item = owned_file(db, file_id, user)
    return Response(item.content, media_type=item.mime)


class Identity(BaseModel):
    real_name: str = Field(min_length=2, max_length=20)
    id_card: str = Field(pattern=r"^TEST-[A-Za-z0-9-]{4,27}$")
    file_id: int


@router.post("/users/me/identity")
def verify_identity(payload: Identity, user: User = BORROWER, db: Session = WRITE):
    item = owned_file(db, payload.file_id, user)
    identity = VerifyRequest(real_name=payload.real_name, fake_id_card=payload.id_card)
    profile = users.verify_profile(db, user, identity, identity_file_id=item.id)
    return ok(profile_view(user, profile))


class BankCard(BaseModel):
    bank_name: str = Field(min_length=1, max_length=80)
    card_no: str = Field(pattern=r"^\d{16,19}$")


def card_view(row):
    return {"card_id": str(row.id), "bank_name": row.bank_name, "card_no": row.last_four, "is_default": row.is_default}


def cards_for(db, user):
    return db.scalars(select(SimulatedCard).where(SimulatedCard.user_id == user.id).order_by(SimulatedCard.id)).all()


@router.get("/users/me/bank-cards")
def list_cards(user: User = BORROWER, db: Session = READ):
    return ok([card_view(row) for row in cards_for(db, user)])


@router.post("/users/me/bank-cards")
def add_card(payload: BankCard, user: User = BORROWER, db: Session = WRITE):
    row = SimulatedCard(user_id=user.id, bank_name=payload.bank_name, last_four=payload.card_no[-4:])
    db.add(row)
    db.commit()
    return ok(card_view(row))


def owned_card(rows, card_id):
    card = next((row for row in rows if row.id == card_id), None)
    if card is None:
        raise HTTPException(404, "模拟卡不存在")
    return card


@router.delete("/users/me/bank-cards/{card_id}")
def remove_card(card_id: int, user: User = BORROWER, db: Session = WRITE):
    db.delete(owned_card(cards_for(db, user), card_id))
    db.commit()
    return ok(None)


@router.put("/users/me/bank-cards/{card_id}/default")
def default_card(card_id: int, user: User = BORROWER, db: Session = WRITE):
    rows = cards_for(db, user)
    owned_card(rows, card_id)
    for row in rows:
        row.is_default = row.id == card_id
    db.commit()
    return ok(None)


def product_view(row):
    return {
        "id": str(row.id), "name": row.name, "description": row.description,
        "min_amount": f"{row.min_amount:.2f}", "max_amount": f"{row.max_amount:.2f}",
        "annual_rate": f"{row.annual_rate_min:.4f}", "min_term": row.min_term, "max_term": row.max_term,
        "repay_type": row.repay_type, "status": int(row.is_active),
        "penalty_daily_rate": f"{row.penalty_daily_rate:.4f}", "prepay_fee_rate": f"{row.prepay_fee_rate:.4f}",
    }


def product_by_id(db, product_id):
    row = db.get(LoanProduct, product_id)
    if row is None:
        raise HTTPException(404, "产品不存在")
    return row


@router.get("/products")
def products(user: User = BORROWER, db: Session = READ):
    rows = db.scalars(select(LoanProduct).where(LoanProduct.is_active.is_(True)).order_by(LoanProduct.id))
    return ok([product_view(row) for row in rows])


@router.get("/products/{product_id}")
def product(product_id: int, user: User = BORROWER, db: Session = READ):
    row = product_by_id(db, product_id)
    if not row.is_active:
        raise HTTPException(404, "产品已下架")
    return ok(product_view(row))


def page(items, offset: int = 0, limit: int = 20):
    offset = max(offset, 0)
    limit = min(max(limit, 1), 100)
    return ok({"items": items[offset:offset+limit], "total": len(items), "offset": offset, "limit": limit})


@router.get("/admin/products")
def admin_products(offset: int = 0, limit: int = 20, user: User = ADMIN, db: Session = READ):
    rows = db.scalars(select(LoanProduct).order_by(LoanProduct.id))
    return page([product_view(row) for row in rows], offset, limit)


class ProductInput(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    min_amount: Decimal = Field(gt=0, max_digits=9, decimal_places=2)
    max_amount: Decimal = Field(gt=0, max_digits=9, decimal_places=2)
    annual_rate: Decimal = Field(ge=0, le=100, decimal_places=2)
    min_term: int = Field(ge=1, le=120)
    max_term: int = Field(ge=1, le=120)
    repay_type: Literal[1, 2, 3]
    penalty_daily_rate: Decimal = Field(ge=0, le=100, decimal_places=4)
    prepay_fee_rate: Decimal = Field(ge=0, le=100, decimal_places=4)

    @model_validator(mode="after")
    def check_range(self):
        if self.max_amount < self.min_amount or self.max_term < self.min_term:
            raise ValueError("贷款金额和期数的上限不得小于下限")
        return self

    def values(self):
        values = self.model_dump(exclude={"min_amount", "max_amount", "annual_rate", "max_term"})
        return {**values, "min_amount_cents": int(self.min_amount * 100),
                "max_amount_cents": int(self.max_amount * 100), "annual_rate_bp": int(self.annual_rate * 100),
                "term_days": self.max_term * 30}


@router.post("/admin/products", status_code=201)
def create_product(payload: ProductInput, user: User = ADMIN, db: Session = WRITE):
    row = LoanProduct(**payload.values())
    db.add(row)
    db.commit()
    return ok(product_view(row))


@router.patch("/admin/products/{product_id}")
def update_product(product_id: int, payload: ProductInput, user: User = ADMIN, db: Session = WRITE):
    row = product_by_id(db, product_id)
    for field, value in payload.values().items():
        setattr(row, field, value)
    db.commit()
    return ok(product_view(row))


class ProductStatus(BaseModel):
    status: Literal[0, 1]


@router.put("/admin/products/{product_id}/status")
def product_status(product_id: int, payload: ProductStatus, user: User = ADMIN, db: Session = WRITE):
    row = product_by_id(db, product_id)
    row.is_active = bool(payload.status)
    db.commit()
    return ok(product_view(row))


@router.get("/messages")
def message_list(offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                 user: User = BORROWER, db: Session = READ):
    owner = Message.user_id == user.id
    total = db.scalar(select(func.count(Message.id)).where(owner))
    rows = db.scalars(select(Message).where(owner).order_by(Message.id.desc()).offset(offset).limit(limit))
    items = [{"id": str(row.id), "title": row.title, "content": row.content, "type": row.type,
              "is_read": row.is_read, "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat()}
             for row in rows]
    return ok({"items": items, "total": total, "offset": offset, "limit": limit})


@router.get("/messages/unread-count")
def unread(user: User = BORROWER, db: Session = READ):
    return ok(messages.unread_count(user, db).model_dump())


@router.put("/messages/{message_id}/read")
def mark_read(message_id: int, user: User = BORROWER, db: Session = WRITE):
    messages.mark_as_read(message_id, user, db)
    return unread(user, db)


@router.get("/admin/users")
def list_users(offset: int = 0, limit: int = 20, keyword: str = "", user: User = ADMIN, db: Session = READ):
    rows = db.execute(select(User, UserProfile).outerjoin(UserProfile, UserProfile.user_id == User.id)
                      .where(User.role == ROLE_BORROWER, User.username.contains(keyword)).order_by(User.id)).all()
    items = []
    for target, profile in rows:
        occupied = occupied_principal(db, target.id)
        items.append({**profile_view(target, profile), "blacklisted": is_blacklisted(target.id, db=db),
                      "occupied_credit": f"{occupied:.2f}", "available_credit": f"{max(target.credit_line - occupied, 0):.2f}"})
    return page(items, offset, limit)


def borrower_by_id(db, user_id):
    target = db.get(User, user_id)
    if target is None or target.role != ROLE_BORROWER:
        raise HTTPException(404, "借款人不存在")
    return target


class Frozen(BaseModel):
    frozen: bool


@router.put("/admin/users/{user_id}/status")
def user_status(user_id: int, payload: Frozen, user: User = ADMIN, db: Session = WRITE):
    borrower_by_id(db, user_id).is_active = not payload.frozen
    if payload.frozen:
        for session in db.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))):
            session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return ok(None)


class CreditLine(BaseModel):
    credit_line: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


@router.put("/admin/users/{user_id}/credit-line")
def set_credit(user_id: int, payload: CreditLine, user: User = ADMIN, db: Session = WRITE):
    target = borrower_by_id(db, user_id)
    if payload.credit_line < occupied_principal(db, user_id):
        raise HTTPException(409, "授信额度不能低于已占用金额")
    target.credit_line = payload.credit_line
    db.commit()
    return ok(None)


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


@router.get("/admin/blacklist")
def blacklist(offset: int = 0, limit: int = 20, user: User = ADMIN, db: Session = READ):
    rows = admin_blacklist.list_blacklist(False, user, db)
    return page([row.model_dump(mode="json") for row in rows], offset, limit)


@router.put("/admin/blacklist/{user_id}")
def add_blacklist(user_id: int, payload: Reason, user: User = ADMIN, db: Session = WRITE):
    return ok(admin_blacklist.create_blacklist(BlacklistCreate(user_id=user_id, reason=payload.reason), user, db))


@router.delete("/admin/blacklist/{user_id}")
def remove_blacklist(user_id: int, user: User = ADMIN, db: Session = WRITE):
    return ok(admin_blacklist.delete_blacklist(user_id, user, db))
