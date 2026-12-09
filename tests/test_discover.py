# -*- coding: utf-8 -*-
"""发现：餐厅列表、筛选、详情、停车、推荐。"""
from tests.conftest import auth


def test_restaurants_requires_login(client):
    assert client.get("/api/restaurants").status_code == 401


def test_restaurants_list(client, user_token):
    r = client.get("/api/restaurants", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 20
    assert len(data["items"]) == data["total"]
    first = data["items"][0]
    assert {"id", "name", "rating", "parking", "reasons"} <= set(first)


def test_restaurants_filter_by_cuisine(client, user_token):
    items = client.get("/api/restaurants", headers=auth(user_token)).json()["items"]
    cuisine = items[0]["cuisine"]
    r = client.get(f"/api/restaurants?cuisine={cuisine}", headers=auth(user_token))
    filtered = r.json()["items"]
    assert filtered and all(i["cuisine"] == cuisine for i in filtered)


def test_restaurants_parking_filter(client, user_token):
    r = client.get("/api/restaurants?parking=1", headers=auth(user_token))
    items = r.json()["items"]
    assert items
    assert all(i["parking"] and i["parking"]["distance_m"] <= 500 for i in items)


def test_restaurant_detail(client, user_token):
    rid = client.get("/api/restaurants", headers=auth(user_token)).json()["items"][0]["id"]
    r = client.get(f"/api/restaurants/{rid}", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert len(data["aspect_rates"]) == 20
    assert data["parking"]
    assert isinstance(data["sample_reviews"], list)
    assert data["dishes"] and data["dishes"][0]["name"]


def test_restaurant_ai_review(client, user_token):
    rid = client.get("/api/restaurants", headers=auth(user_token)).json()["items"][0]["id"]
    r = client.get(f"/api/restaurants/{rid}/ai-review", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["summary"]
    assert isinstance(data["ai"], bool)


def test_restaurant_parking_endpoint(client, user_token):
    rid = client.get("/api/restaurants", headers=auth(user_token)).json()["items"][0]["id"]
    r = client.get(f"/api/restaurants/{rid}/parking", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["restaurant"]["id"] == rid
    assert data["parking"] and data["parking"][0]["distance_m"] <= 1000


def test_restaurant_404(client, user_token):
    assert client.get("/api/restaurants/R999", headers=auth(user_token)).status_code == 404


def test_recommend_with_preferences(client, user_token):
    r = client.get("/api/recommend?prefer=口感,停车&top=5", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["prefer"] == ["口感", "停车"]
    assert len(data["items"]) == 5
    assert all(i["reasons"] for i in data["items"])
