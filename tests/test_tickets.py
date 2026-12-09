# -*- coding: utf-8 -*-
"""售后工单：状态机流转 + 接口全流程。"""
import pytest

from backend import services
from tests.conftest import auth


def _first_order(client, token):
    """取一个可售后（未退款）的订单，避免测试之间互相影响。"""
    r = client.get("/api/orders", headers=auth(token))
    assert r.status_code == 200
    orders = [o for o in r.json() if o["status"] != "已退款"]
    assert orders, "演示数据里应该有可售后的订单"
    return orders[0]


def test_create_ticket(client, user_token):
    order = _first_order(client, user_token)
    # 用「投诉」类型：不满足自动处理规则，会进入待审核（转人工）
    r = client.post("/api/tickets", json={
        "order_no": order["order_no"], "type": "投诉",
        "reason": "客服态度", "description": "投诉测试",
    }, headers=auth(user_token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "待审核"
    assert data["ticket_no"].startswith("TK")
    assert data["events"][0]["status"] == "待审核"


def test_create_ticket_wrong_order(client, user_token):
    r = client.post("/api/tickets", json={
        "order_no": "SO000000000000", "type": "退款", "description": "x",
    }, headers=auth(user_token))
    assert r.status_code == 400


def test_full_state_machine(client, user_token, agent_token):
    # 选「已签收」订单：退货不会触发自动处理，能完整走人工流转
    orders = client.get("/api/orders", headers=auth(user_token)).json()
    order = next(o for o in orders if o["status"] == "已签收")
    created = client.post("/api/tickets", json={
        "order_no": order["order_no"], "type": "退货", "description": "测试流转",
    }, headers=auth(user_token)).json()
    assert created["status"] == "待审核"
    no = created["ticket_no"]

    steps = [("approve", "处理中"), ("ship_back", "待寄回"),
             ("received", "退款中"), ("refunded", "已完成")]
    for action, expect in steps:
        r = client.post(f"/api/tickets/{no}/action", json={"action": action},
                        headers=auth(agent_token))
        assert r.status_code == 200, r.text
        assert r.json()["status"] == expect

    detail = client.get(f"/api/tickets/{no}", headers=auth(agent_token)).json()
    assert len(detail["events"]) == 5          # 提交 + 4 次流转
    assert detail["order"]["status"] == "已退款"


def test_invalid_transition(client, user_token, agent_token):
    order = _first_order(client, user_token)
    no = client.post("/api/tickets", json={
        "order_no": order["order_no"], "type": "价保", "description": "x",
    }, headers=auth(user_token)).json()["ticket_no"]

    # 待审核状态直接 received 不合法
    r = client.post(f"/api/tickets/{no}/action", json={"action": "received"},
                    headers=auth(agent_token))
    assert r.status_code == 400


def test_transitions_table():
    assert services.TRANSITIONS["待审核"]["approve"] == ("处理中", "客服审核通过，进入处理流程")
    assert "refunded" in services.TRANSITIONS["退款中"]
