"""健康检查接口。

这两个接口没有任何业务意义，专门用来排查环境问题：
- /health     服务起没起来
- /health/db  数据库连不连得上

以后你改完代码，先点这两个，它们正常说明基础是稳的，再去测业务接口。
"""

from fastapi import APIRouter
from sqlalchemy import text

from app.core.database import engine

router = APIRouter(tags=["健康检查"])


@router.get("/health", summary="服务是否活着")
def health():
    return {"status": "ok", "service": "loan-platform-api", "version": "0.1.0"}


@router.get("/health/db", summary="数据库是否连得上")
def health_db():
    # 真的去数据库里执行一条最简单的 SQL，能返回 1 就说明连接是通的
    with engine.connect() as conn:
        value = conn.execute(text("SELECT 1")).scalar_one()
    return {"db": "ok", "result": value}
