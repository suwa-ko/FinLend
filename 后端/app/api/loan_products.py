"""贷款产品（借款人端）。

两个接口，都不需要登录：
    GET /api/loan-products        可借的产品列表（只看上架的）
    GET /api/loan-products/{id}   产品详情

为什么不需要登录：产品列表就像商品页，没登录的人也该能先看看有哪些能借。
真正需要登录的是「提交借款申请」，那属于账务模块（另一个同学负责）。

注意：这里只返回 is_active=True 的产品。
已经下架的产品，借款人既看不到列表里，也打不开详情（会返回 404）。
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.loan_product import LoanProduct
from app.schemas.loan_product import LoanProductOut

router = APIRouter(prefix="/api/loan-products", tags=["贷款产品"])


@router.get(
    "",
    response_model=list[LoanProductOut],
    summary="可借的产品列表（只看上架的）",
)
def list_products(db: Session = Depends(get_db)):
    # .is_(True) 会生成 is_active = 1，比 == True 更明确（也避免某些数据库的怪行为）
    products = db.scalars(
        select(LoanProduct)
        .where(LoanProduct.is_active.is_(True))
        .order_by(LoanProduct.id)
    ).all()
    return products


@router.get(
    "/{product_id}",
    response_model=LoanProductOut,
    summary="产品详情（只看上架的）",
    responses={404: {"description": "产品不存在，或者已经下架"}},
)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(LoanProduct, product_id)

    # 注意这里把「不存在」和「已下架」都返回 404。
    # 从借款人的角度看，下架的产品就等于不存在，不需要告诉他「这个产品存在但下架了」。
    if product is None or not product.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="没有找到这个产品，可能已经下架了",
        )

    return product
