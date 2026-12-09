# -*- coding: utf-8 -*-
"""足迹与个人资料。"""
from tests.conftest import auth


def test_footprints_requires_login(client):
    assert client.get("/api/footprints").status_code == 401


def test_add_list_clear_footprints(client, user_token):
    client.delete("/api/footprints", headers=auth(user_token))
    r = client.post("/api/footprints", json={
        "kind": "restaurant", "ref": "R01", "title": "楼外楼·孤山店",
    }, headers=auth(user_token))
    assert r.status_code == 200

    client.post("/api/footprints", json={"kind": "question", "ref": "", "title": "退款多久到账"},
                headers=auth(user_token))

    rows = client.get("/api/footprints", headers=auth(user_token)).json()
    assert len(rows) == 2
    assert rows[0]["title"] == "退款多久到账"      # 最新的在前

    r = client.delete("/api/footprints", headers=auth(user_token))
    assert r.json()["deleted"] == 2
    assert client.get("/api/footprints", headers=auth(user_token)).json() == []


def test_same_restaurant_dedup(client, user_token):
    client.delete("/api/footprints", headers=auth(user_token))
    for _ in range(3):
        client.post("/api/footprints", json={"kind": "restaurant", "ref": "R02", "title": "测试餐厅"},
                    headers=auth(user_token))
    rows = client.get("/api/footprints", headers=auth(user_token)).json()
    assert len(rows) == 1


def test_profile_stats(client, user_token):
    r = client.get("/api/profile", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["username"] == "xiaomei"
    stats = data["stats"]
    assert stats["orders"] > 0
    assert stats["tickets"] >= 0
    assert "footprints" in stats
