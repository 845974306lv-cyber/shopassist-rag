# -*- coding: utf-8 -*-
"""AI 工单自动化：能自动办结的直接办，办不了的转人工。"""
from sqlalchemy import select

from backend.models import Order, RefundRecord, User
from tests.conftest import auth


def _make_order(db, order_no, status, amount):
    user = db.scalar(select(User).where(User.username == "xiaomei"))
    o = Order(order_no=order_no, user_id=user.id, shop_name="自动化测试店",
              item_name="测试商品", amount=amount, status=status)
    db.add(o)
    db.commit()
    return o


def test_auto_refund_for_unshipped_small_amount(client, user_token, agent_token, db):
    order = _make_order(db, "SOAUTO000001", "待发货", 59.9)
    r = client.post("/api/tickets", json={
        "order_no": order.order_no, "type": "退款", "description": "自动退款测试",
    }, headers=auth(user_token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["auto"]["handled"] is True
    assert data["status"] == "已完成"
    assert data["auto_handled"] is True

    detail = client.get(f"/api/tickets/{data['ticket_no']}", headers=auth(agent_token)).json()
    assert detail["order"]["status"] == "已退款"

    rec = db.scalar(select(RefundRecord).where(RefundRecord.order_no == order.order_no))
    assert rec is not None and rec.status == "success"


def test_return_for_delivered_order_goes_to_human(client, user_token, db):
    order = _make_order(db, "SOAUTO000002", "已签收", 399.0)
    r = client.post("/api/tickets", json={
        "order_no": order.order_no, "type": "退货", "description": "已签收退货，需要人工",
    }, headers=auth(user_token))
    data = r.json()
    assert data["auto"]["handled"] is False
    assert data["status"] == "待审核"
    assert data["auto_handled"] is False
    assert "转人工" in data["auto"]["reason"]


def test_invoice_auto_completes_without_refund(client, user_token, db):
    order = _make_order(db, "SOAUTO000003", "已完成", 199.0)
    r = client.post("/api/tickets", json={
        "order_no": order.order_no, "type": "发票", "description": "开票",
    }, headers=auth(user_token))
    data = r.json()
    assert data["auto"]["handled"] is True
    assert data["status"] == "已完成"
    rec = db.scalar(select(RefundRecord).where(RefundRecord.order_no == order.order_no))
    assert rec is None       # 发票不应产生退款流水


def test_manual_auto_endpoint(client, user_token, agent_token, db):
    order = _make_order(db, "SOAUTO000004", "已签收", 88.0)
    r = client.post("/api/tickets", json={
        "order_no": order.order_no, "type": "投诉", "description": "投诉测试",
    }, headers=auth(user_token))
    no = r.json()["ticket_no"]
    resp = client.post(f"/api/tickets/{no}/auto", headers=auth(agent_token))
    assert resp.status_code == 200
    assert resp.json()["handled"] is False


def test_auto_endpoint_forbidden_for_user(client, user_token):
    r = client.post("/api/tickets/TK000000000000/auto", headers=auth(user_token))
    assert r.status_code == 403
