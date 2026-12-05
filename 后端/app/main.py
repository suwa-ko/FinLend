"""程序入口。

uvicorn 启动时找的就是这个文件里的 app 对象：
    uvicorn app.main:app --reload
读法：跑到 app 这个包 -> 找 main.py -> 取里面的 app 变量。
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    admin,
    admin_blacklist,
    admin_messages,
    admin_products,
    auth,
    credit,
    health,
    ledger,
    loan_products,
    messages,
    users,
    web,
)
from app.core.config import CORS_ORIGINS, UPLOAD_DIR

app = FastAPI(
    title="模拟借贷平台 API",
    version="0.2.0",
    description=(
        "高校课程设计演示项目，所有数据均为模拟，"
        "不涉及真实支付、真实征信、真实身份证或银行卡，也无任何真实资金划转。"
    ),
)

# 允许别人的网页（前端）来调我们的接口，不去拦跨域请求
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,  # 我们用 JWT 放请求头，不靠 cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

# 确保上传目录存在（StaticFiles 要求目录已经存在，否则应用启动就会报错）
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# 把 uploads/ 挂成 /static：这样浏览器访问 /static/xxx.png 就能拿到磁盘上的那张图
app.mount("/static", StaticFiles(directory=UPLOAD_DIR), name="static")

# 每做完一个模块，就在这里挂一个 router
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(users.router)
app.include_router(loan_products.router)
app.include_router(admin_products.router)
app.include_router(admin_blacklist.router)
app.include_router(admin_messages.router)
app.include_router(messages.router)
app.include_router(credit.router)
app.include_router(web.router)
app.include_router(ledger.router)


@app.exception_handler(HTTPException)
async def api_error(request: Request, exc: HTTPException):
    if not request.url.path.startswith("/api/v1/"):
        return await http_exception_handler(request, exc)
    detail = exc.detail
    if isinstance(detail, dict):
        return JSONResponse({**detail, "data": None}, status_code=exc.status_code, headers=exc.headers)
    return JSONResponse({"code": exc.status_code, "message": str(detail), "data": None},
                        status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if not request.url.path.startswith("/api/v1/"):
        return await request_validation_exception_handler(request, exc)
    return JSONResponse({"code": "VALIDATION_ERROR", "message": "请检查填写的内容", "data": None},
                        status_code=422)


@app.get("/", tags=["首页"], summary="接口总览")
def read_root():
    return {
        "name": "模拟借贷平台 API",
        "version": "0.2.0",
        "docs": "/docs",
        "health": "/health",
        "db_health": "/health/db",
    }
