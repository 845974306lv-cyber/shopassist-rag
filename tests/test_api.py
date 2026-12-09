# -*- coding: utf-8 -*-
"""订单、首页与数据隔离。"""
from sqlalchemy import select

from backend.models import Order, User
from tests.conftest import auth


def test_home(client, user_token):
    r = client.get("/api/home", headers=auth(user_token))
    assert r.status_code == 200
    data = r.json()
    assert data["user"]["name"] == "小美"
    assert len(data["quick_entries"]) == 4
    assert data["stats"]["documents"] > 0


def test_orders_only_own(client, user_token, db):
    """普通用户只能看到自己的订单。"""
    me = db.scalar(select(User).where(User.username == "xiaomei"))
    my_count = len(db.scalars(select(Order).where(Order.user_id == me.id)).all())

    r = client.get("/api/orders", headers=auth(user_token))
    assert r.status_code == 200
    assert len(r.json()) == my_count


def test_order_detail_404_for_others(client, user_token, db):
    """别人家的订单查不到（返回 404，不泄露存在性）。"""
    me = db.scalar(select(User).where(User.username == "xiaomei"))
    other = db.scalar(select(Order).where(Order.user_id != me.id))
    if other is None:
        # 演示数据里如果没有别人的订单，就造一个
        other = Order(order_no="SO999999999999", user_id=1, item_name="测试商品",
                      amount=1.0, status="待发货")
        other.user_id = me.id + 100
        db.add(other)
        db.commit()

    r = client.get(f"/api/orders/{other.order_no}", headers=auth(user_token))
    assert r.status_code == 404


def test_agent_sees_all_orders(client, agent_token, db):
    total = len(db.scalars(select(Order)).all())
    r = client.get("/api/orders", headers=auth(agent_token))
    assert r.status_code == 200
    assert len(r.json()) == total
