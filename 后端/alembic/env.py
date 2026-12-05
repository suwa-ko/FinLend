"""Alembic 运行时真正干活的地方：连上数据库、找出所有模型、对比出差异。

大白话：你以后每加一个表、改一个字段，就运行
    alembic revision --autogenerate -m "说明"
这个文件负责去数据库里看一眼「现在长什么样」，再回头看代码里「应该是什样」，
把两者的差别写成一份迁移脚本。

你平时不用改这个文件。
"""

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# 把项目根目录塞进 import 路径，保证下面几行 import 一定能找到 app 包
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import DATABASE_URL  # noqa: E402
from app.core.database import Base  # noqa: E402
import app.models  # noqa: E402,F401  # 关键：让所有模型文件被加载，Alembic 才「看得见」这些表

config = context.config

# 用项目里统一的那份数据库地址，避免 alembic.ini 和代码里写两遍、改漏一处
config.set_main_option("sqlalchemy.url", DATABASE_URL)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic 对比差异时要用的「标准答案」：所有模型定义的集合
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式：只生成 SQL 语句，不真的连数据库（课程作业基本用不到）。"""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在线模式：真的连上数据库执行迁移（你平时用的就是这条）。"""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        # SQLite 的老毛病：默认不许跨线程复用连接，这里放开
        connect_args={"check_same_thread": False},
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # SQLite 不支持大部分的 ALTER TABLE，开了 batch 模式后，
            # Alembic 会用「建新表→拷数据→删旧表→改名」的方式模拟出改表效果
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
