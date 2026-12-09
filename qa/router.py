# -*- coding: utf-8 -*-
"""路由：先判断问题类型，再决定走哪条链路。

三路：
1. greeting  闲聊/问候 → 固定话术，不消耗模型；
2. order     订单/物流查询 → 查 MySQL（演示表 orders）；
3. policy    售后政策 → 进 RAG。

为什么要路由：
- 闲聊走 RAG 会检索出一堆无关政策，答非所问；
- 订单类问题答案在数据库里，检索文档永远查不到；
- 先分流，既省钱又准。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from base import Config, logger

# ---------- 问候 ----------
_GREETING = re.compile(r"^(你好|您好|hi|hello|在吗|在不在|有人吗|你是谁|你叫什么)", re.I)
_GREETING_REPLY = (
    "你好，我是 ShopAssist 售后助手，可以帮你查订单物流、解答退款/退货/运费/发票/价保等问题。"
    "请直接描述你的问题，例如「退款多久到账？」"
)

# ---------- 订单 ----------
_ORDER_KEYWORDS = re.compile(r"(订单|物流|快递|发货|到哪|签收|单号|运单)")
_ORDER_ID = re.compile(r"(SO\d{8,20})", re.I)


@dataclass
class RouteResult:
    kind: str                     # greeting / order / policy
    reply: Optional[str] = None   # greeting 时直接返回的话术
    order_id: Optional[str] = None
    query: str = ""               # 进入 RAG 的 query


class Router:
    def __init__(self) -> None:
        self.conf = Config()

    def route(self, query: str) -> RouteResult:
        q = (query or "").strip()
        if not q:
            return RouteResult(kind="greeting", reply="请输入你的问题～", query=q)

        if _GREETING.match(q) and len(q) <= 12:
            return RouteResult(kind="greeting", reply=_GREETING_REPLY, query=q)

        if _ORDER_KEYWORDS.search(q):
            m = _ORDER_ID.search(q)
            return RouteResult(
                kind="order",
                order_id=m.group(1).upper() if m else None,
                query=q,
            )

        return RouteResult(kind="policy", query=q)

    # ---------- 订单查询 ----------
    def query_order(self, order_id: str) -> str:
        """查订单表；没配数据库或没有这张表时，返回友好提示而不是报错。"""
        try:
            import pymysql

            conn = pymysql.connect(
                host=self.conf.MYSQL_HOST, port=self.conf.MYSQL_PORT,
                user=self.conf.MYSQL_USER, password=self.conf.MYSQL_PASSWORD,
                database=self.conf.MYSQL_DB, charset="utf8mb4",
                cursorclass=pymysql.cursors.DictCursor, connect_timeout=3,
            )
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT order_id, status, amount, logistics_no, carrier, created_at, shipped_at "
                    "FROM orders WHERE order_id=%s", (order_id,),
                )
                row = cur.fetchone()
            conn.close()
        except Exception as e:                      # 数据库不可用不应影响其他链路
            logger.warning(f"订单查询失败: {e}")
            return "订单查询服务暂时不可用，请稍后再试，或提供订单号让人工客服帮你查。"

        if not row:
            return f"没有查到订单 {order_id}，请核对订单号是否正确。"

        parts = [
            f"订单 {row['order_id']}：",
            f"状态 {row['status']}",
            f"实付 ¥{row['amount']}",
        ]
        if row.get("logistics_no"):
            parts.append(f"快递 {row['carrier']}，单号 {row['logistics_no']}")
        if row.get("shipped_at"):
            parts.append(f"发货时间 {row['shipped_at']}")
        return "，".join(parts) + "。"

    def handle(self, query: str) -> RouteResult:
        """路由 + 立即能答的直接答（greeting / order）。"""
        res = self.route(query)
        if res.kind == "greeting":
            return res
        if res.kind == "order":
            if res.order_id:
                res.reply = self.query_order(res.order_id)
            else:
                res.reply = "请提供订单号（例如 SO20261201001），我帮你查物流和状态。"
        return res
