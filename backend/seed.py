# -*- coding: utf-8 -*-
"""初始化演示数据：用户、订单、工单、知识库文档、FAQ。

首次启动时自动执行（表为空才灌数据），也可以手动：
    python -m backend.seed
"""
from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from base import Config
from backend.db import engine, session_scope
from backend.models import (
    Base, Conversation, Faq, KbDocument, Order, Ticket, TicketEvent, User,
)

conf = Config()
random.seed(7)

SHOP_NAMES = ["京东自营旗舰店", "顺丰优选官方店", "天猫超市", "小米官方旗舰店", "网易严选"]
ITEMS = [
    ("无线蓝牙耳机 Pro 降噪版", "白色 / 标准版", 399.00),
    ("跑步鞋 缓震透气", "42 码 / 黑", 459.00),
    ("人体工学椅 护腰款", "灰色 / 带脚踏", 1299.00),
    ("纯棉四件套 1.8m 床", "雾霾蓝", 269.00),
    ("氨基酸洁面乳 120g", "敏感肌适用", 89.00),
    ("云南高山蓝莓 125g*4 盒", "新鲜直发", 59.90),
    ("机械键盘 87 键", "茶轴 / 白光", 499.00),
    ("小米保温杯 500ml", "钛金属色", 129.00),
    ("蓝牙音箱 便携款", "深空灰", 299.00),
    ("空气炸锅 5L", "米白 / 不粘内胆", 399.00),
    ("成猫粮 5kg", "鸡肉味", 189.00),
    ("洗衣液 3kg 补充装", "薰衣草香", 69.90),
]


def _order_no(i: int) -> str:
    return f"SO{datetime.now():%Y%m%d}{i:04d}"


def _ticket_no(i: int) -> str:
    return f"TK{datetime.now():%Y%m%d}{i:04d}"


def seed() -> None:
    Base.metadata.create_all(engine)

    with session_scope() as db:
        # ---------- 用户（三种角色，演示账号密码都是 123456） ----------
        if not db.scalar(select(User)):
            from backend.security import hash_password

            pwd = hash_password("123456")
            db.add_all([
                User(username="xiaomei", password_hash=pwd, role="user",
                     name="小美", phone="138****8888", level="黑卡会员"),
                User(username="agent", password_hash=pwd, role="agent",
                     name="客服小周", phone="139****6666", level="售后组"),
                User(username="admin", password_hash=pwd, role="admin",
                     name="运营管理员", phone="137****0000", level="平台运营"),
            ])
            db.flush()

        user = db.scalar(select(User).where(User.role == "user").order_by(User.id))
        if user is None:
            return

        # ---------- 订单 ----------
        if not db.scalar(select(Order)):
            now = datetime.now()
            # 40 条订单：状态/时间/承运商/运单号按真实规则生成，前 5 条固定用于演示
            plan = (
                ["已发货", "已发货", "已签收", "已签收", "已完成"]
                + ["待发货"] * 6 + ["已发货"] * 6 + ["已签收"] * 8
                + ["已完成"] * 9 + ["已退款"] * 6
            )
            random.shuffle(plan)
            plan[0], plan[1], plan[2], plan[3], plan[4] = (
                "已发货", "已发货", "已签收", "已签收", "已完成")

            carriers = [
                ("顺丰速运", "SF", 12),
                ("京东物流", "JD", 12),
                ("中通快递", "ZT", 12),
                ("圆通速递", "YT", 13),
            ]

            for i, status in enumerate(plan, start=1):
                name, spec, price = ITEMS[(i - 1) % len(ITEMS)]
                qty = 1 if price >= 200 else random.choice([1, 1, 2])
                created = now - timedelta(days=i * 1.6, hours=random.randint(0, 20))
                carrier, waybill = "", ""
                shipped = delivered = None

                if status != "待发货":
                    carrier, prefix, digits = random.choice(carriers)
                    waybill = prefix + "".join(random.choices("0123456789", k=digits))
                    shipped = min(created + timedelta(days=1, hours=random.randint(1, 8)),
                                  now - timedelta(hours=3))
                if status in ("已签收", "已完成", "已退款"):
                    delivered = min(shipped + timedelta(days=random.randint(1, 3),
                                                        hours=random.randint(0, 12)),
                                    now - timedelta(hours=1))

                db.add(Order(
                    order_no=f"JD{datetime.now():%Y%m%d}{i:04d}",
                    user_id=user.id,
                    shop_name=random.choice(SHOP_NAMES),
                    item_name=name, spec=spec, quantity=qty,
                    amount=round(price * qty, 2), status=status,
                    carrier=carrier, logistics_no=waybill,
                    created_at=created, shipped_at=shipped, delivered_at=delivered,
                ))
            db.flush()

        # ---------- 工单 ----------
        if not db.scalar(select(Ticket)):
            orders = list(db.scalars(select(Order).order_by(Order.id)))
            demo = [
                (orders[2], "退货", "商品有瑕疵", "耳机左耳有电流声，申请退货退款。", "待寄回",
                 [("待审核", "用户提交退货申请"), ("处理中", "客服审核通过"), ("待寄回", "请于 7 天内寄回商品")]),
                (orders[1], "物流", "物流三天没更新", "显示已发货但三天没有轨迹，帮忙催一下。", "处理中",
                 [("待审核", "用户提交物流咨询"), ("处理中", "已联系快递核实")]),
                (orders[4], "价保", "降价 50 元", "刚买完就降价了，申请价保。", "已完成",
                 [("待审核", "用户提交价保申请"), ("处理中", "已核实价格"), ("已完成", "差价 50 元已退回")]),
            ]
            for i, (order, typ, reason, desc, status, events) in enumerate(demo, start=1):
                t = Ticket(
                    ticket_no=_ticket_no(i), order_id=order.id, user_id=user.id,
                    type=typ, reason=reason, description=desc,
                    status=status, source="用户自助", assignee="售后组-小周",
                    expect_amount=min(order.amount, 50.0) if typ == "价保" else order.amount,
                )
                db.add(t)
                db.flush()
                for st, note in events:
                    db.add(TicketEvent(ticket_id=t.id, status=st, note=note, operator="系统"))

        # ---------- 知识库文档 ----------
        if not db.scalar(select(KbDocument)):
            from ingestion.chunker import build_chunks
            from backend.models import KbDocumentVersion

            chunks = build_chunks(conf.RAW_DIR, conf.PARENT_SIZE, conf.CHILD_SIZE, conf.CHUNK_OVERLAP)
            by_doc: dict[str, int] = {}
            for c in chunks:
                by_doc[str(c["source"])] = by_doc.get(str(c["source"]), 0) + 1
            for src, cnt in sorted(by_doc.items()):
                title = src.replace(".md", "")
                for c in chunks:
                    if str(c["source"]) == src:
                        title = str(c["doc_title"])
                        break
                db.add(KbDocument(source=src, title=title, chunks=cnt, status="已索引", version=1))
                # 存一份 v1 快照，保证版本管理从一开始就可用
                path = conf.RAW_DIR / src
                if path.exists():
                    db.add(KbDocumentVersion(source=src, version=1,
                                             content=path.read_text(encoding="utf-8"), chunks=cnt))

        # ---------- FAQ ----------
        if not db.scalar(select(Faq)):
            faq_path = Path(conf.DATA_DIR) / "faq.csv"
            if faq_path.exists():
                with faq_path.open(encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        db.add(Faq(question=row["question"], answer=row["answer"],
                                   category=row.get("category", "通用")))

        # ---------- 演示对话（让看板/质检/A-B 一打开就有数据） ----------
        if not db.scalar(select(Conversation)):
            samples = [
                ("退款多久能到账", "退款审核通过后按原路退回，支付宝/微信 1-3 个工作日。", "policy",
                 '[{"title":"退款规则"}]', 860, "ok", "hybrid_rerank", "B", 3),
                ("七天无理由从哪天开始算", "从签收次日开始计算 7 个自然日。", "policy",
                 '[{"title":"退货与换货规则"}]', 920, "ok", "hybrid", "A", 2),
                ("退货运费谁承担", "质量问题商家承担，七天无理由由买家承担。", "policy",
                 '[{"title":"运费规则"}]', 780, "ok", "hybrid", "A", 2),
                ("生鲜坏了怎么赔", "", "policy", "[]", 21000, "bad", "hybrid_rerank", "B", 1),
                ("你好", "你好，我是 ShopAssist 售后助手。", "greeting", "[]", 60, "ok",
                 "hybrid_rerank", "B", 1),
                ("发票怎么开", "订单详情 → 申请开票 → 填写抬头。", "policy",
                 '[{"title":"发票规则"}]', 1100, "ok", "hybrid", "A", 1),
            ]
            for q, a, route, src, lat, quality, mode, variant, days_ago in samples:
                db.add(Conversation(
                    session_id="demo", question=q, answer=a, route=route, sources=src,
                    latency_ms=lat, quality=quality, retrieval_mode=mode, variant=variant,
                    created_at=datetime.now() - timedelta(days=days_ago),
                ))

    print("seed 完成：用户/订单/工单/知识库/FAQ 已就绪")


if __name__ == "__main__":
    seed()
