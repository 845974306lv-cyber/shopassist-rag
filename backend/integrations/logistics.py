# -*- coding: utf-8 -*-
"""物流查询适配器。

设计：统一接口 + 多实现，config.ini 的 [integrations] logistics 决定用哪个。
- mock      ：本地模拟（默认），根据订单发货时间生成轨迹，演示/开发用；
- kuaidi100 ：预留，填了 key 后才能用（这里只留骨架，不发起真实请求）。

接真实快递 100 的步骤（上线时）：
1. config 里填 customer/key；
2. 实现 _request() 调它的实时查询接口；
3. 把返回的 data 映射成统一结构 [{time, status, desc}]。
"""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta
from typing import Protocol

from base import Config

conf = Config()


class LogisticsProvider(Protocol):
    name: str

    def track(self, order) -> list[dict]:
        ...


class MockProvider:
    """本地模拟物流：按承运商生成京东/顺丰风格的轨迹（确定性）。"""

    name = "mock"

    CITIES = ["杭州西湖营业部", "杭州转运中心", "上海分拨中心", "南京中转场", "绍兴集散中心"]

    def track(self, order) -> list[dict]:
        carrier = order.carrier or "快递"
        shipped = order.shipped_at or order.created_at or datetime.now()
        delivered = order.delivered_at
        rnd = random.Random(int(hashlib.md5(order.order_no.encode()).hexdigest(), 16) % 10**8)

        c1 = rnd.choice(self.CITIES)
        c2 = rnd.choice([c for c in self.CITIES if c != c1])

        events = [
            (shipped, "已揽收", f"{carrier} 已收取快件，快件已发出，正发往【{c1}】"),
            (shipped + timedelta(hours=rnd.randint(4, 9)), "运输中", f"快件已到达【{c1}】，正在分拣"),
            (shipped + timedelta(hours=rnd.randint(12, 20)), "运输中", f"快件已从【{c1}】发出，正发往【{c2}】"),
        ]
        if delivered:
            events.append((delivered - timedelta(hours=rnd.randint(2, 6)), "派送中",
                           f"{carrier} 快递员正在派送，请保持电话畅通"))
            events.append((delivered, "已签收", f"快件已签收，签收人：本人，感谢使用{carrier}"))
        else:
            latest = min(datetime.now(), shipped + timedelta(hours=rnd.randint(22, 30)))
            events.append((latest, "运输中", f"快件正在发往【{c2}】，请耐心等待"))

        events.sort(key=lambda x: x[0], reverse=True)
        return [{"time": t.strftime("%Y-%m-%d %H:%M"), "status": s, "desc": d}
                for t, s, d in events]


def latest_event(order) -> dict | None:
    events = MockProvider().track(order)
    return events[0] if events else None


class Kuaidi100Provider:
    """快递 100（骨架）：未配置 key 时直接抛错，提示去配置。"""

    name = "kuaidi100"

    def __init__(self) -> None:
        self.key = conf._get("integrations", "kuaidi100_key", "")   # noqa: SLF001

    def track(self, order) -> list[dict]:
        if not self.key:
            raise RuntimeError("未配置 kuaidi100_key，无法使用真实物流查询")
        # TODO: 调快递100接口，把结果映射成统一结构
        raise NotImplementedError("快递100 适配器待接入")


def get_provider() -> LogisticsProvider:
    kind = conf._get("integrations", "logistics", "mock").lower()   # noqa: SLF001
    return Kuaidi100Provider() if kind == "kuaidi100" else MockProvider()
