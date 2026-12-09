# -*- coding: utf-8 -*-
"""区域搜索、路线估算、收藏。"""
from tests.conftest import auth


def test_nearby_returns_sorted(client, user_token):
    r = client.get("/api/restaurants/nearby?lat=30.254&lng=120.16&radius=1200",
                   headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    items = data["items"]
    assert items
    dists = [i["distance_from_point_m"] for i in items]
    assert dists == sorted(dists)
    assert all(d <= 1200 for d in dists)


def test_route_estimate(client, user_token):
    r = client.get("/api/route?from_lat=30.254&from_lng=120.16&to_lat=30.2535&to_lng=120.1442",
                   headers=auth(user_token))
    assert r.status_code == 200
    d = r.json()
    assert d["distance_m"] > 0
    assert d["walk_min"] >= 1
    assert d["mode"] == "straight_line"


def test_favorites_crud(client, user_token):
    client.delete("/api/favorites/R01", headers=auth(user_token))

    r = client.post("/api/favorites", json={"ref": "R01", "title": "楼外楼·孤山店"},
                    headers=auth(user_token))
    assert r.status_code == 200

    data = client.get("/api/favorites", headers=auth(user_token)).json()
    assert "R01" in data["refs"]
    assert any(i["ref"] == "R01" for i in data["items"])

    r = client.delete("/api/favorites/R01", headers=auth(user_token))
    assert r.json()["deleted"] == 1
    data = client.get("/api/favorites", headers=auth(user_token)).json()
    assert "R01" not in data["refs"]


def test_favorites_requires_login(client):
    assert client.get("/api/favorites").status_code == 401


def test_nearby_radius_limit(client, user_token):
    r = client.get("/api/restaurants/nearby?lat=30.254&lng=120.16&radius=100",
                   headers=auth(user_token))
    assert r.status_code == 200
    assert isinstance(r.json()["items"], list)
