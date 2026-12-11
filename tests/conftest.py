# -*- coding: utf-8 -*-
"""pytest 公共配置。

关键点：在导入 backend 之前把数据库指到临时文件，
避免测试污染开发库 data/app.db。
"""
import os
import tempfile
from pathlib import Path

import pytest

TEST_DB = Path(tempfile.gettempdir()) / "shopassist_test.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["SHOPASSIST_DB"] = str(TEST_DB)
os.environ["SHOPASSIST_USE_SQLITE"] = "1"        # 测试强制 SQLite，不连开发 MySQL
os.environ["SHOPASSIST_SKIP_QA"] = "1"           # 测试不生成 2 万条 QA
os.environ["SHOPASSIST_SKIP_REBUILD"] = "1"     # 测试里不重建向量索引

from fastapi.testclient import TestClient  # noqa: E402

from backend.db import SessionLocal  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def cleanup_uploads():
    """测试上传的文件在结束后清掉，避免污染 data/raw。"""
    yield
    from base import Config

    uploads = Config().RAW_DIR / "uploads"
    for name in ("member-day.md", "tmp-del.md", "x.md"):
        p = uploads / name
        if p.exists():
            p.unlink()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:      # with 会触发 lifespan（建表 + seed）
        yield c


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(scope="session")
def user_token(client):
    r = client.post("/api/auth/login", json={"username": "xiaomei", "password": "123456"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="session")
def agent_token(client):
    r = client.post("/api/auth/login", json={"username": "agent", "password": "123456"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="session")
def admin_token(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "123456"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
