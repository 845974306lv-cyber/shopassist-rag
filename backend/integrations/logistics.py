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
from datetime import datetime, timedelta
from typing import Protocol

from base import Config

conf = Config()


class LogisticsProvider(Protocol):
    name: str

    def track(self, order) -> list[dict]:
        ...


class MockProvider:
    """本地模拟物流：确定性生成，方便演示和测试。"""

    name = "mock"

    def track(self, order) -> list[dict]:
        base = order.shipped_at or order.created_at or datetime.now()
        seed = int(hashlib.md5(order.order_no.encode()).hexdigest(), 16) % 100
        steps = [
            ("已揽收", f"{order.carrier or '快递'}已揽收，包裹正在前往分拣中心"),
            ("运输中", "包裹已到达【杭州转运中心】"),
            ("运输中", "包裹已从【杭州转运中心】发出"),
            ("派送中", "快递员正在派送，请保持电话畅通"),
            ("已签收", "包裹已签收，感谢使用"),
        ]
        events = []
        for i, (status, desc) in enumerate(steps):
            t = base + timedelta(hours=6 * i + seed % 5)
            events.append({
                "time": t.strftime("%Y-%m-%d %H:%M"),
                "status": status,
                "desc": desc,
            })
        return events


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
