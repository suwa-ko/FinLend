"""用户资料 / 模拟实名 / 修改密码 接口。

六个接口，全都要登录才能用（都依赖 get_current_user）：
    GET  /api/users/me/profile            查自己的资料
    PUT  /api/users/me/profile            改昵称 / 手机号
    POST /api/users/me/verify             提交模拟实名
    POST /api/users/me/avatar             上传头像
    GET  /api/users/me/blacklist-status   我是否被拉黑
    PUT  /api/users/me/password           修改密码
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core import config
from app.core.config import MAX_AVATAR_BYTES, UPLOAD_DIR
from app.core.database import get_db
from app.core.images import detect_image_type, save_image
from app.core.security import hash_password, verify_password
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.models.user_profile import VERIFY_VERIFIED, VERIFY_UNVERIFIED, UserProfile
from app.schemas.blacklist import BlacklistStatusOut
from app.schemas.profile import ProfileOut, ProfileUpdate, VerifyRequest
from app.schemas.user import ChangePasswordRequest, MessageOut
from app.services.blacklist import get_active_entry

router = APIRouter(prefix="/api/users", tags=["用户资料"])


def _mask_id_card(raw: str) -> str:
    """把测试证件号变成掩码：只留后 4 位。

    "TEST-0001-5678" -> "****5678"

    注意这个函数的设计意图：完整号码在内存里用完就扔，绝不写进数据库。
    """
    return "****" + raw[-4:]


def _get_or_create_profile(db: Session, user: User) -> UserProfile:
    """拿到当前用户的资料；如果还没有，就当场建一条空的。

    大白话：这样用户注册之后不需要额外的「初始化资料」步骤，
    第一次访问资料接口时自动补一张空表记录，叫「懒创建」。
    """
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    if profile is not None:
        return profile

    profile = UserProfile(user_id=user.id, verify_status=VERIFY_UNVERIFIED)
    db.add(profile)
    db.flush()
    return profile


@router.get(
    "/me/profile",
    response_model=ProfileOut,
    summary="查我的资料（没有就自动创建一条空的）",
)
def read_my_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = _get_or_create_profile(db, current_user)
    db.commit()
    return profile


@router.put(
    "/me/profile",
    response_model=ProfileOut,
    summary="改我的资料（昵称 / 手机号）",
    responses={409: {"description": "手机号已被别的账号绑定"}},
)
def update_my_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """只改你传上来的字段，没传的保持原样。

    exclude_unset=True 的意思是：只取「请求里真的出现过的字段」，
    这样前端只改昵称时，不会把手机号顺手清空。
    """
    profile = _get_or_create_profile(db, current_user)
    changes = payload.model_dump(exclude_unset=True)
    if config.SMS_MODE != "demo" and "phone" in changes and changes["phone"] != profile.phone:
        raise HTTPException(403, "当前无法在资料页变更绑定手机号")

    # 手机号要查重：一个手机号只能绑一个账号
    new_phone = changes.get("phone")
    if new_phone is not None:
        occupied = db.scalar(
            select(UserProfile).where(
                UserProfile.phone == new_phone,
                UserProfile.user_id != current_user.id,
            )
        )
        if occupied is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="这个手机号已经被别的账号绑定了",
            )

    for field_name, value in changes.items():
        setattr(profile, field_name, value)

    db.commit()
    db.refresh(profile)
    return profile


@router.post(
    "/me/verify",
    response_model=ProfileOut,
    summary="提交模拟实名（只留证件号后 4 位）",
    responses={
        409: {"description": "已经实名过了"},
        422: {"description": "填写的内容不符合规则（例如填了真实身份证格式）"},
    },
)
def verify_me(
    payload: VerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """模拟实名。

    三步：
    1. 检查有没有实名过，实名过就不许再来（避免反复改姓名）
    2. 存姓名 + 证件号掩码（完整号码不落库）
    3. 状态改成已实名，记下时间
    """
    return verify_profile(db, current_user, payload)


def verify_profile(db: Session, user: User, payload: VerifyRequest, identity_file_id: int | None = None):
    profile = _get_or_create_profile(db, user)

    if profile.verify_status == VERIFY_VERIFIED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="你已经完成模拟实名，不用重复提交",
        )

    profile.real_name = payload.real_name
    # 关键一行：传进去的是完整测试号，存下来的是掩码
    profile.id_card_masked = _mask_id_card(payload.fake_id_card)
    profile.verify_status = VERIFY_VERIFIED
    profile.verified_at = datetime.now(timezone.utc)
    profile.identity_file_id = identity_file_id

    db.commit()
    db.refresh(profile)
    return profile


@router.post(
    "/me/avatar",
    response_model=ProfileOut,
    summary="上传头像（测试图片）",
    responses={
        400: {"description": "传的不是 jpg / png / webp 图片"},
        413: {"description": "图片超过 2MB"},
    },
)
async def upload_avatar(
    file: UploadFile = File(..., description="jpg / png / webp，最大 2MB"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """上传一张测试图片当头像。

    四步，顺序很重要：
    1. 先限大小（最多读 2MB + 1 字节，多的不读，防止有人拿大文件把内存撑爆）
    2. 再看文件头判断类型（不信文件名后缀）
    3. 用随机文件名存盘
    4. 把 /static/xxx.png 这个路径记到资料里
    """
    # 为什么 read() 要传一个数字：传了之后它最多读这么多字节，
    # 我们多读 1 个字节，就能判断"是不是超了"
    data = await file.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="图片太大了，不能超过 2MB",
        )

    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="你传了一个空文件",
        )

    ext = detect_image_type(data)
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="这不是一张正常的图片（只收 jpg / png / webp）",
        )

    profile = _get_or_create_profile(db, current_user)
    profile.avatar_url = save_image(data, ext, UPLOAD_DIR)
    db.commit()
    db.refresh(profile)
    return profile


@router.get(
    "/me/blacklist-status",
    response_model=BlacklistStatusOut,
    summary="我是否在黑名单里",
)
def my_blacklist_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """让借款人自己知道「我是不是被拉黑了、为什么」。

    为什么要有这个接口：如果只是拦着不让他借款、又不告诉他原因，
    用户会一脸懵，客服也解释不清。把原因摆出来，体验好很多。
    """
    entry = get_active_entry(db, current_user.id)
    if entry is None:
        return BlacklistStatusOut(is_blacklisted=False)

    return BlacklistStatusOut(
        is_blacklisted=True,
        reason=entry.reason,
        blacklisted_at=entry.created_at,
    )


@router.put(
    "/me/password",
    response_model=MessageOut,
    summary="修改密码（会作废所有已登录会话）",
    responses={400: {"description": "当前密码不对，或新密码与当前密码相同"}},
)
def change_my_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """修改自己的登录密码。

    三件事，顺序不能错：
    1. 先验证旧密码 —— 防止别人拿到你的令牌就把密码改掉
    2. 新密码不能和旧的相同 —— 不然等于没改
    3. 把所有还在生效的长票作废 —— 安全惯例：密码改了，
       之前登录过的设备都应该掉线，必须用新密码重新登录
    """
    if not verify_password(payload.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前密码不对",
        )

    if payload.new_password == payload.old_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码不能和当前密码一样",
        )

    current_user.password_hash = hash_password(payload.new_password)

    # 作废该用户所有还生效的续期令牌
    now = datetime.now(timezone.utc)
    active_tokens = db.scalars(
        select(RefreshToken).where(
            RefreshToken.user_id == current_user.id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for token_record in active_tokens:
        token_record.revoked_at = now

    db.commit()

    return MessageOut(
        detail=f"密码已修改，{len(active_tokens)} 个登录会话已失效，请用新密码重新登录",
    )
