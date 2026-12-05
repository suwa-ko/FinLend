"""数据库连接。

大白话：
- engine（引擎）= 通向数据库的那根水管，全局只要一根。
- SessionLocal = 水龙头工厂，每来一个请求就接一个水龙头（会话），用完关掉。
- Base = 所有数据表的「老祖宗」，每个表都继承它，SQLAlchemy 才认得出这些表。
"""

from fastapi import Depends
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import DATABASE_URL

# check_same_thread=False：
# SQLite 默认不允许一个连接被多个线程轮流用，而 FastAPI 处理请求是多线程的，
# 所以要把这个限制关掉，否则会报 "SQLite objects created in a thread can only be used in that same thread"。
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(engine, "connect")
def enable_foreign_keys(connection, _record):
    connection.execute("PRAGMA foreign_keys = ON")

# 会话工厂：调用 SessionLocal() 就得到一个新的数据库会话
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,  # 不自动把内存改动刷进数据库，什么时候提交我们说了算，行为更好预测
    expire_on_commit=False,  # 提交之后对象上的字段还能读，接口返回数据时不会突然报错
)


class Base(DeclarativeBase):
    """所有数据表模型的父类。以后写 User 模型就是 class User(Base)。"""


def get_db():
    """FastAPI 的依赖函数：给每个接口配一个数据库会话，接口跑完自动关闭。

    用法是在接口参数里写 db: Session = Depends(get_db)，
    这样不用在每个接口里手写打开/关闭，也不会忘记关导致连接泄漏。
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_write_db(db: Session = Depends(get_db)) -> Session:
    db.execute(text("BEGIN IMMEDIATE"))
    return db
