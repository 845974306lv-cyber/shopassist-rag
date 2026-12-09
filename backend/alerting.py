# -*- coding: utf-8 -*-
"""告警规则：把「系统异常」变成可读的告警列表。

规则（阈值可按业务调）：
1. 5xx 比例 > 5%（且样本 >= 20）；
2. 平均响应 > 3000ms（且样本 >= 20）；
3. 待处理工单 >= 10；
4. 深度健康检查不通过；
5. 近 24h 失败会话占比 > 20%。

支持企业微信/飞书 webhook：配置了 [alerts] webhook_url 才会真的推送，
否则只在接口里返回（本地开发不打扰）。
"""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from base import Config, logger
from backend import health, monitoring
from backend.models import Conversation, Ticket

conf = Config()
_last_sent: dict[str, float] = {}
_DEDUP_SECONDS = 600          # 同类告警 10 分钟内只推一次


def _pending_tickets(db: Session) -> int:
    return db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.status.in_(["待审核", "处理中", "待寄回", "退款中"])
        )
    ) or 0


def _bad_conv_ratio(db: Session) -> tuple[int, float]:
    since = datetime.now() - timedelta(hours=24)
    total = db.scalar(select(func.count(Conversation.id))
                      .where(Conversation.created_at >= since)) or 0
    bad = db.scalar(select(func.count(Conversation.id))
                    .where(Conversation.created_at >= since, Conversation.quality == "bad")) or 0
    return bad, (bad / total if total else 0.0)


def evaluate(db: Session) -> dict:
    snap = monitoring.snapshot()
    alerts: list[dict] = []

    if snap["requests_total"] >= 20:
        ratio = snap["requests_5xx"] / snap["requests_total"]
        if ratio > 0.05:
            alerts.append({
                "level": "critical", "rule": "5xx_ratio",
                "title": "接口错误率过高",
                "detail": f"5xx 占比 {ratio:.1%}（{snap['requests_5xx']}/{snap['requests_total']}）",
            })

    if snap["requests_total"] >= 20 and snap["avg_latency_ms"] > 3000:
        alerts.append({
            "level": "warning", "rule": "latency",
            "title": "平均响应过慢",
            "detail": f"平均 {snap['avg_latency_ms']}ms，超过 3000ms",
        })

    pending = _pending_tickets(db)
    if pending >= 10:
        alerts.append({
            "level": "warning", "rule": "ticket_backlog",
            "title": "售后工单积压",
            "detail": f"待处理 {pending} 单，建议加派客服",
        })

    h = health.deep()
    if h["status"] != "ok":
        bad = [c["name"] for c in h["checks"] if not c["ok"]]
        alerts.append({
            "level": "critical", "rule": "health",
            "title": "系统健康检查异常",
            "detail": "异常项：" + "、".join(bad),
        })

    bad_conv, ratio = _bad_conv_ratio(db)
    if ratio > 0.2:
        alerts.append({
            "level": "warning", "rule": "answer_quality",
            "title": "近 24h 回答失败率偏高",
            "detail": f"失败 {bad_conv} 条，占比 {ratio:.0%}",
        })

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "level": "critical" if any(a["level"] == "critical" for a in alerts)
        else ("warning" if alerts else "ok"),
        "alerts": alerts,
        "snapshot": snap,
    }


def _webhook_send(payload: dict) -> None:
    url = conf._get("alerts", "webhook_url", "")      # noqa: SLF001
    if not url:
        return
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=3).read()
        logger.info("告警已推送到 webhook")
    except Exception as e:                            # noqa: BLE001
        logger.warning(f"告警推送失败：{e}")


def check_and_notify(db: Session) -> dict:
    result = evaluate(db)
    now = time.time()
    for a in result["alerts"]:
        key = a["rule"]
        if now - _last_sent.get(key, 0) < _DEDUP_SECONDS:
            continue
        _last_sent[key] = now
        _webhook_send({"msgtype": "text", "text": {"content": f"[ShopAssist] {a['title']}：{a['detail']}"}})
    return result
