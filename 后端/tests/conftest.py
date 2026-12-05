"""测试的公共准备（pytest 会自动找到这个文件，文件名必须是 conftest.py）。

为什么需要它：
如果测试直接连 loan.db，你跑第二遍就会碰到「用户名已存在」，
测试就变成只能成功跑一次的一次性东西，很烦。

所以这里给每个测试单独开一个「内存数据库」：
- 不落地成文件（sqlite:// 三个斜杠后面什么都不写就是内存库）
- 每个测试开始时是空的，跑完就丢掉
- 测试之间互不影响，也不会弄脏你自己的 loan.db
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  确保所有模型都注册到 Base.metadata 上，create_all 才建得出表
from app.core import config
from app.core.database import Base, get_db
from app.main import app

# 临时放「这一次测试用的会话工厂」，给下面的 db fixture 用
_state: dict = {}


@pytest.fixture()
def client(monkeypatch):
    """给一个测试专用的空数据库 + 一个能调接口的客户端。"""
    monkeypatch.setattr(config, "SMS_MODE", "demo")
    engine = create_engine(
        "sqlite://",  # 内存数据库，不落盘
        connect_args={"check_same_thread": False},
        # 内存库默认「每个连接一份独立的数据」，用 StaticPool 强制大家共用同一份，
        # 否则接口写进去的数据，你在测试里查会查不到
        poolclass=StaticPool,
    )
    # 按模型定义把表建出来（注意：测试里不走 alembic，直接建，快）
    Base.metadata.create_all(engine)

    TestingSession = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
    _state["session"] = TestingSession

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    # 关键一句：把接口里原本连 loan.db 的 get_db，换成本次测试的内存库
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    # 收尾：把替换撤掉，否则会影响下一个测试
    app.dependency_overrides.clear()
    engine.dispose()
    _state.clear()


@pytest.fixture()
def db(client):
    """直接查测试数据库用，用来验证「接口到底往库里写了什么」。

    注意它依赖 client，所以 request 里要同时写上 (client, db)，
    顺序无所谓，pytest 会先准备 client。
    """
    session = _state["session"]()
    try:
        yield session
    finally:
        session.close()
