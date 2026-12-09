# -*- coding: utf-8 -*-
"""数据库连接与会话管理。

两种模式：
1. SQLite（默认）：零配置，文件在 data/app.db；
2. MySQL：在 config.ini 的 [db] url 填 mysql+pymysql://...；
   连不上会自动回退 SQLite，并打一条 warning（保证本地永远能跑）。
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from base import Config, logger

conf = Config()
DB_PATH = Path(conf.DB_PATH)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _build_engine():
    candidates = []
    if conf.DB_URL:
        candidates.append((conf.DB_URL, {}))
    candidates.append((
        f"sqlite:///{DB_PATH.as_posix()}",
        {"connect_args": {"check_same_thread": False}},
    ))

    for url, extra in candidates:
        try:
            eng = create_engine(url, pool_pre_ping=True, future=True, **extra)
            with eng.connect() as conn:          # 主动探活
                conn.execute(text("SELECT 1"))
            logger.info(f"业务库连接成功：{url.split('@')[-1]}")
            return eng
        except Exception as e:                   # noqa: BLE001
            logger.warning(f"业务库连接失败（{url.split('@')[-1]}），尝试下一个：{e}")
    raise RuntimeError("没有可用的业务数据库")


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI 依赖注入用：每个请求一个 session，用完自动关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Session:
    """脚本/启动时手动用：with session_scope() as db: ..."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
