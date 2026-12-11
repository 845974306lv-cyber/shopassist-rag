# -*- coding: utf-8 -*-
"""业务数据模型：用户、订单、售后工单、工单事件、对话、知识库文档、FAQ。

设计原则：
1. 订单和工单是「业务实体」，和 RAG 解耦，AI 只是售后入口之一；
2. 工单有完整状态机（TicketEvent 记录每一次流转），这是商用系统的核心；
3. 对话单独落库，便于做数据看板和质检。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, default="")
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    # user=普通用户 / agent=客服 / admin=管理员
    role: Mapped[str] = mapped_column(String(16), default="user")
    name: Mapped[str] = mapped_column(String(64))
    phone: Mapped[str] = mapped_column(String(32), default="")
    level: Mapped[str] = mapped_column(String(16), default="普通会员")
    avatar: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    shop_name: Mapped[str] = mapped_column(String(64), default="")
    item_name: Mapped[str] = mapped_column(String(255))
    item_image: Mapped[str] = mapped_column(String(255), default="")
    spec: Mapped[str] = mapped_column(String(64), default="")
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    amount: Mapped[float] = mapped_column(Float, default=0.0)
    # 待发货 / 已发货 / 已签收 / 已完成 / 已退款
    status: Mapped[str] = mapped_column(String(16), default="待发货")
    carrier: Mapped[str] = mapped_column(String(32), default="")
    logistics_no: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(16))          # 退款/退货/换货/价保/发票/投诉
    reason: Mapped[str] = mapped_column(String(128), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    expect_amount: Mapped[float] = mapped_column(Float, default=0.0)
    # 待审核 / 处理中 / 待寄回 / 退款中 / 已完成 / 已驳回 / 已取消
    status: Mapped[str] = mapped_column(String(16), default="待审核")
    source: Mapped[str] = mapped_column(String(16), default="用户自助")  # 用户自助 / AI客服 / 人工
    assignee: Mapped[str] = mapped_column(String(32), default="")
    auto_handled: Mapped[int] = mapped_column(Integer, default=0)       # 1 = AI 自动处理完成
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    events: Mapped[list["TicketEvent"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketEvent.id"
    )


class TicketEvent(Base):
    __tablename__ = "ticket_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"))
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(255), default="")
    operator: Mapped[str] = mapped_column(String(32), default="系统")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    ticket: Mapped["Ticket"] = relationship(back_populates="events")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), index=True, default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text, default="")
    route: Mapped[str] = mapped_column(String(16), default="policy")   # greeting/order/policy
    sources: Mapped[str] = mapped_column(Text, default="")             # JSON 字符串
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    # 检索模式：dense / hybrid / hybrid_rerank（用于 A/B 统计）
    retrieval_mode: Mapped[str] = mapped_column(String(20), default="hybrid_rerank")
    variant: Mapped[str] = mapped_column(String(4), default="")        # A / B（实验分组）
    # 质检：ok / suspect（可疑，需人工看）/ bad（明显失败）
    quality: Mapped[str] = mapped_column(String(16), default="ok")
    reviewed: Mapped[int] = mapped_column(Integer, default=0)
    review_note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class KbDocument(Base):
    __tablename__ = "kb_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(128), unique=True)      # refund.md
    title: Mapped[str] = mapped_column(String(255), default="")
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="已索引")
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class KbDocumentVersion(Base):
    """知识库版本快照：每次覆盖上传前，把旧内容存一份，支持回滚。"""

    __tablename__ = "kb_document_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(128), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[str] = mapped_column(Text, default="")
    chunks: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Faq(Base):
    __tablename__ = "faqs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(String(255))
    answer: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32), default="通用")


class Footprint(Base):
    """浏览足迹：看过的餐厅、问过的问题（按用户存，最多保留 50 条）。"""

    __tablename__ = "footprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="restaurant")   # restaurant / question
    ref: Mapped[str] = mapped_column(String(64), default="")              # 餐厅 id 或空
    title: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Favorite(Base):
    """收藏（想去清单）。"""

    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("user_id", "ref", name="uq_fav_user_ref"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ref: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class QaPair(Base):
    """MySQL 高频问答库：BM25 检索 + 模板回答，命中就不走 RAG。"""

    __tablename__ = "qa_pairs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(String(512), index=True)
    answer: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(32), default="通用", index=True)
    source: Mapped[str] = mapped_column(String(128), default="")
    hit_count: Mapped[int] = mapped_column(Integer, default=0)


class RefundRecord(Base):
    """退款流水：对接支付渠道后，每一次退款都要留痕（对账、审计用）。"""

    __tablename__ = "refund_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"))
    order_no: Mapped[str] = mapped_column(String(32), index=True)
    amount: Mapped[float] = mapped_column(Float, default=0.0)
    channel: Mapped[str] = mapped_column(String(32), default="mock")      # mock/alipay/wechat
    transaction_id: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16), default="success")    # success/failed/processing
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
