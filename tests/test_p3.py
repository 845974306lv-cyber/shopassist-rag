# -*- coding: utf-8 -*-
"""P3：趋势、会话质检、告警。"""
from backend import services
from backend.models import Conversation
from tests.conftest import auth


def test_quality_rules():
    assert services._quality_of("policy", "", "", 100) == "bad"
    assert services._quality_of("policy", "生成失败：401", "[]", 100) == "bad"
    assert services._quality_of("policy", "答案", "[]", 100) == "suspect"
    assert services._quality_of("policy", "答案", '[{"title":"x"}]', 100) == "ok"
    assert services._quality_of("greeting", "你好", "[]", 100) == "ok"
    assert services._quality_of("policy", "答案", '[{"title":"x"}]', 30000) == "suspect"


def test_trend(client, agent_token):
    r = client.get("/api/metrics/trend?days=7", headers=auth(agent_token))
    assert r.status_code == 200
    data = r.json()
    assert len(data["series"]) == 7
    assert {"date", "conversations", "tickets", "refund_amount"} <= set(data["series"][0])
    assert "route_dist" in data and "ticket_dist" in data


def test_conversations_and_review(client, agent_token, db):
    conv = Conversation(session_id="t1", question="退款多久到账", answer="1-3 个工作日",
                        route="policy", sources='[{"title":"refund"}]',
                        latency_ms=800, quality="ok", reviewed=0)
    db.add(conv)
    db.commit()
    db.refresh(conv)

    r = client.get("/api/conversations", headers=auth(agent_token))
    assert r.status_code == 200
    assert any(c["id"] == conv.id for c in r.json())

    r = client.post(f"/api/conversations/{conv.id}/review",
                    json={"reviewed": True, "note": "抽检通过"},
                    headers=auth(agent_token))
    assert r.status_code == 200
    assert r.json()["reviewed"] is True


def test_conversations_requires_staff(client, user_token):
    assert client.get("/api/conversations", headers=auth(user_token)).status_code == 403


def test_alerts(client, agent_token, admin_token):
    r = client.get("/api/alerts", headers=auth(agent_token))
    assert r.status_code == 200
    data = r.json()
    assert data["level"] in ("ok", "warning", "critical")
    assert isinstance(data["alerts"], list)
    assert "snapshot" in data

    r = client.post("/api/alerts/check", headers=auth(admin_token))
    assert r.status_code == 200

    assert client.post("/api/alerts/check", headers=auth(agent_token)).status_code == 403
