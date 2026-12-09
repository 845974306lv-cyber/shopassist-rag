# -*- coding: utf-8 -*-
"""退款适配器：模拟支付渠道，真实接入时替换实现即可。

- mock    ：立即成功，返回模拟流水号（默认）；
- alipay  ：预留，需要 app_id / 私钥 / 证书。

真实接入时，refund() 里要做：
1. 组装退款单（商户订单号、退款金额、退款原因）；
2. 调渠道退款接口；
3. 处理异步回调（验签、更新退款单状态）。
"""
from __future__ import annotations

import random
import time
import uuid

from base import Config

conf = Config()


class RefundProvider:
    name = "base"

    def refund(self, order_no: str, amount: float) -> dict:
        raise NotImplementedError


class MockRefundProvider(RefundProvider):
    name = "mock"

    def refund(self, order_no: str, amount: float) -> dict:
        # 模拟渠道耗时，便于观察接口延迟
        time.sleep(random.uniform(0.05, 0.2))
        return {
            "channel": self.name,
            "transaction_id": "MOCK" + uuid.uuid4().hex[:20].upper(),
            "amount": round(float(amount), 2),
            "status": "success",
        }


class AlipayRefundProvider(RefundProvider):
    name = "alipay"

    def __init__(self) -> None:
        self.app_id = conf._get("integrations", "alipay_app_id", "")    # noqa: SLF001

    def refund(self, order_no: str, amount: float) -> dict:
        if not self.app_id:
            raise RuntimeError("未配置 alipay_app_id，无法使用支付宝退款")
        raise NotImplementedError("支付宝退款适配器待接入")


def get_provider() -> RefundProvider:
    kind = conf._get("integrations", "payment", "mock").lower()        # noqa: SLF001
    return AlipayRefundProvider() if kind == "alipay" else MockRefundProvider()
