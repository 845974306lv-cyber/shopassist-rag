# -*- coding: utf-8 -*-
"""认证与权限：密码哈希、令牌、接口鉴权。"""
from backend.security import create_token, decode_token, hash_password, verify_password


def test_password_hash_roundtrip():
    hashed = hash_password("123456")
    assert hashed != "123456"
    assert verify_password("123456", hashed)
    assert not verify_password("wrong", hashed)


def test_password_empty_hash():
    assert not verify_password("123456", "")


def test_token_roundtrip():
    class FakeUser:
        id = 42
        role = "agent"

    token = create_token(FakeUser())
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["role"] == "agent"


def test_login_success(client):
    r = client.post("/api/auth/login", json={"username": "xiaomei", "password": "123456"})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "user"
    assert body["token"]


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": "xiaomei", "password": "bad"})
    assert r.status_code == 401


def test_orders_requires_login(client):
    assert client.get("/api/orders").status_code == 401


def test_metrics_forbidden_for_user(client, user_token):
    r = client.get("/api/metrics", headers={"Authorization": f"Bearer {user_token}"})
    assert r.status_code == 403


def test_metrics_allowed_for_agent(client, agent_token):
    r = client.get("/api/metrics", headers={"Authorization": f"Bearer {agent_token}"})
    assert r.status_code == 200
    assert "tickets_total" in r.json()


def test_rebuild_forbidden_for_agent(client, agent_token):
    r = client.post("/api/kb/rebuild", headers={"Authorization": f"Bearer {agent_token}"})
    assert r.status_code == 403


def test_ticket_action_forbidden_for_user(client, user_token):
    r = client.post("/api/tickets/TK202601010001/action",
                    json={"action": "approve"},
                    headers={"Authorization": f"Bearer {user_token}"})
    assert r.status_code == 403
