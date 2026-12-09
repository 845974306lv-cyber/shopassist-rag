# -*- coding: utf-8 -*-
"""知识库上传/删除 + 缓存降级。"""
from backend import cache, services
from tests.conftest import auth

SAMPLE = """# 会员日专属售后规则

## 一、会员日退款

会员日（每月 8 日）下单的商品，退款审核时长缩短为 12 小时。

## 二、会员日价保

会员日商品支持 30 天价保，比其他商品多 15 天。
"""


def test_upload_markdown(client, admin_token):
    r = client.post(
        "/api/kb/upload",
        files={"file": ("member-day.md", SAMPLE.encode("utf-8"), "text/markdown")},
        headers=auth(admin_token),
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["source"] == "member-day.md"
    assert data["chunks"] >= 2
    assert data["status"] == "已索引"


def test_upload_forbidden_for_user(client, user_token):
    r = client.post(
        "/api/kb/upload",
        files={"file": ("x.md", b"# x\n\n## y\n\nz", "text/markdown")},
        headers=auth(user_token),
    )
    assert r.status_code == 403


def test_upload_unsupported_type(client, admin_token):
    r = client.post(
        "/api/kb/upload",
        files={"file": ("x.exe", b"binary", "application/octet-stream")},
        headers=auth(admin_token),
    )
    assert r.status_code == 400


def test_delete_doc_requires_admin(client, agent_token, admin_token):
    # 先上传一个，确保存在
    client.post("/api/kb/upload",
                files={"file": ("tmp-del.md", "# t\n\n## a\n\nb", "text/markdown")},
                headers=auth(admin_token))
    r = client.delete("/api/kb/docs/tmp-del.md", headers=auth(agent_token))
    assert r.status_code == 403

    r = client.delete("/api/kb/docs/tmp-del.md", headers=auth(admin_token))
    assert r.status_code == 200


def test_cache_memory_fallback():
    cache.set("t:key", {"v": 1}, ttl=5)
    assert cache.get("t:key") == {"v": 1}
    cache.delete("t:key")
    assert cache.get("t:key") is None
