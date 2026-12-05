"""贷款产品（管理端）。

四个接口，全部要求是管理员：
    GET    /api/admin/loan-products        所有产品（含已下架的）
    POST   /api/admin/loan-products        新建产品
    PUT    /api/admin/loan-products/{id}   修改产品
    DELETE /api/admin/loan-products/{id}   下架产品（软删除）

为什么 DELETE 不是真删数据库里的行？
    因为以后「借款申请」会引用产品 id。如果真删了，
    那些历史借款记录就查不到自己借的是哪个产品了，报表全废。
    所以这里用的是「软删除」：只把 is_active 改成 False，数据留着。
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.loan_product import LoanProduct
from app.models.user import User
from app.schemas.loan_product import LoanProductCreate, LoanProductOut, LoanProductUpdate

router = APIRouter(prefix="/api/admin/loan-products", tags=["管理端-贷款产品"])


@router.get(
    "",
    response_model=list[LoanProductOut],
    summary="所有产品（含已下架的）",
)
def admin_list_products(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    products = db.scalars(select(LoanProduct).order_by(LoanProduct.id)).all()
    return products


@router.post(
    "",
    response_model=LoanProductOut,
    status_code=status.HTTP_201_CREATED,
    summary="新建产品",
    responses={422: {"description": "参数不合法（比如额度上限小于下限）"}},
)
def create_product(
    payload: LoanProductCreate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    # model_dump() 把 Pydantic 对象变成普通字典，正好可以直接展开成模型参数
    product = LoanProduct(**payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.put(
    "/{product_id}",
    response_model=LoanProductOut,
    summary="修改产品",
    responses={404: {"description": "产品不存在"}},
)
def update_product(
    product_id: int,
    payload: LoanProductUpdate,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    product = db.get(LoanProduct, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="产品不存在"
        )

    # 只改传上来的字段，没传的保持原样
    changes = payload.model_dump(exclude_unset=True)
    for field_name, value in changes.items():
        setattr(product, field_name, value)

    # 改完之后再检查一次区间关系。
    # 为什么不在 schema 里查？因为这里可能只改了一个字段（比如只把上限调小），
    # 得跟数据库里现有的下限比较才知道对不对。
    if product.max_amount_cents < product.min_amount_cents:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="最大可借额度不能小于最小可借额度",
        )

    db.commit()
    db.refresh(product)
    return product


@router.delete(
    "/{product_id}",
    response_model=LoanProductOut,
    summary="下架产品（软删除，数据保留）",
    responses={404: {"description": "产品不存在"}},
)
def delete_product(
    product_id: int,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    product = db.get(LoanProduct, product_id)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="产品不存在"
        )

    product.is_active = False
    db.commit()
    db.refresh(product)
    return product
