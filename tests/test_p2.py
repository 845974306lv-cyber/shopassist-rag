# -*- coding: utf-8 -*-
"""P2：物流轨迹、退款流水、监控指标、健康检查。"""
from tests.conftest import auth


def test_tracking_for_shipped_order(client, user_token):
    orders = client.get("/api/orders", headers=auth(user_token)).json()
    shipped = next((o for o in orders if o["logistics_no"]), None)
    assert shipped, "演示数据里应有已发货订单"

    r = client.get(f"/api/orders/{shipped['order_no']}/tracking", headers=auth(user_token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["provider"] == "mock"
    assert len(data["events"]) >= 3
    assert data["events"][0]["status"] in ("已揽收", "运输中", "派送中", "已签收")


def test_tracking_unknown_order(client, user_token):
    r = client.get("/api/orders/SO000000000000/tracking", headers=auth(user_token))
    assert r.status_code == 404


def test_refund_creates_record(client, user_token, agent_token):
    order = client.get("/api/orders", headers=auth(user_token)).json()[0]
    ticket = client.post("/api/tickets", json={
        "order_no": order["order_no"], "type": "退款", "description": "P2 退款流水测试",
    }, headers=auth(user_token)).json()
    no = ticket["ticket_no"]

    for action in ("approve", "refund", "refunded"):
        r = client.post(f"/api/tickets/{no}/action", json={"action": action},
                        headers=auth(agent_token))
        assert r.status_code == 200, r.text

    refunds = client.get("/api/refunds", headers=auth(agent_token)).json()
    assert refunds, "退款完成后应有一条流水"
    rec = refunds[0]
    assert rec["order_no"] == order["order_no"]
    assert rec["channel"] == "mock"
    assert rec["transaction_id"].startswith("MOCK")
    assert rec["status"] == "success"


def test_refunds_forbidden_for_user(client, user_token):
    r = client.get("/api/refunds", headers=auth(user_token))
    assert r.status_code == 403


def test_prometheus_metrics(client):
    client.get("/health")
    r = client.get("/metrics")
    assert r.status_code == 200
    body = r.text
    assert "shopassist_uptime_seconds" in body
    assert "shopassist_requests_total" in body


def test_health_deep(client):
    r = client.get("/api/health/deep")
    assert r.status_code == 200
    data = r.json()
    names = {c["name"] for c in data["checks"]}
    assert {"数据库", "缓存", "向量索引", "大模型"} <= names
    assert data["status"] in ("ok", "degraded")


def test_monitor_requires_staff(client, user_token, agent_token):
    assert client.get("/api/monitor", headers=auth(user_token)).status_code == 403
    r = client.get("/api/monitor", headers=auth(agent_token))
    assert r.status_code == 200
    assert "requests_total" in r.json()
