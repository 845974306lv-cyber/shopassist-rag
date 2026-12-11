# -*- coding: utf-8 -*-
"""业务服务层：订单、工单、知识库、指标、AI 对话。

路由层只做参数校验和返回，业务逻辑都放这里，便于复用和测试。
"""
from __future__ import annotations

import json
import hashlib
import threading
import time
from pathlib import Path
from datetime import date, datetime, timedelta
from typing import Iterator

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from base import Config, logger
from backend import cache
from backend.integrations import logistics as logistics_api
from backend.integrations import payment as payment_api
from backend.models import (
    Conversation, Faq, Favorite, Footprint, KbDocument, KbDocumentVersion, Order, RefundRecord, Ticket, TicketEvent, User,
)

conf = Config()

# ---------------- 工单状态机 ----------------
# 当前状态 -> {动作: (下一状态, 默认说明)}
TRANSITIONS = {
    "待审核": {
        "approve": ("处理中", "客服审核通过，进入处理流程"),
        "reject": ("已驳回", "客服审核不通过"),
        "cancel": ("已取消", "用户取消申请"),
    },
    "处理中": {
        "ship_back": ("待寄回", "请用户在 7 天内寄回商品"),
        "refund": ("退款中", "无需寄回，直接发起退款"),
        "complete": ("已完成", "已处理完成"),
        "reject": ("已驳回", "不符合售后条件"),
    },
    "待寄回": {
        "received": ("退款中", "商家已签收退回商品，发起退款"),
    },
    "退款中": {
        "refunded": ("已完成", "退款已原路退回"),
    },
}


# ---------------- 订单 ----------------
def list_orders(db: Session, status: str | None = None, user_id: int | None = None,
                limit: int = 50) -> list[dict]:
    stmt = select(Order).order_by(Order.created_at.desc()).limit(limit)
    if user_id is not None:
        stmt = select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()).limit(limit)
    if status and status != "全部":
        stmt = select(Order).where(Order.status == status).order_by(Order.created_at.desc()).limit(limit)
        if user_id is not None:
            stmt = select(Order).where(Order.user_id == user_id, Order.status == status) \
                .order_by(Order.created_at.desc()).limit(limit)
    rows = list(db.scalars(stmt))
    return [_order_dict(o) for o in rows]


def get_order(db: Session, order_no: str, user_id: int | None = None) -> dict | None:
    o = db.scalar(select(Order).where(Order.order_no == order_no))
    if o is None:
        return None
    if user_id is not None and o.user_id != user_id:
        return None
    return _order_dict(o)


def get_tracking(db: Session, order_no: str, user_id: int | None = None) -> dict | None:
    """物流轨迹：接的是适配器（mock 或真实渠道）。"""
    o = db.scalar(select(Order).where(Order.order_no == order_no))
    if o is None or (user_id is not None and o.user_id != user_id):
        return None
    provider = logistics_api.get_provider()
    try:
        events = provider.track(o)
    except Exception as e:                       # noqa: BLE001
        raise ValueError(f"物流查询失败：{e}")
    return {
        "order_no": o.order_no,
        "carrier": o.carrier or "未发货",
        "logistics_no": o.logistics_no or "",
        "provider": provider.name,
        "events": events,
    }


def list_refunds(db: Session, limit: int = 50) -> list[dict]:
    rows = list(db.scalars(select(RefundRecord).order_by(RefundRecord.created_at.desc()).limit(limit)))
    return [{
        "id": r.id, "order_no": r.order_no, "amount": round(r.amount, 2),
        "channel": r.channel, "transaction_id": r.transaction_id, "status": r.status,
        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M"),
    } for r in rows]


def _order_dict(o: Order) -> dict:
    from backend.integrations.logistics import latest_event
    from backend.images import item_image as _item_image

    latest = latest_event(o) if o.logistics_no else None
    return {
        "order_no": o.order_no,
        "shop_name": o.shop_name,
        "item_name": o.item_name,
        "spec": o.spec,
        "quantity": o.quantity,
        "amount": round(o.amount, 2),
        "status": o.status,
        "carrier": o.carrier,
        "logistics_no": o.logistics_no,
        "image": _item_image(o.item_name),
        "latest_event": latest,
        "created_at": o.created_at.strftime("%Y-%m-%d %H:%M"),
        "shipped_at": o.shipped_at.strftime("%Y-%m-%d %H:%M") if o.shipped_at else None,
        "delivered_at": o.delivered_at.strftime("%Y-%m-%d %H:%M") if o.delivered_at else None,
    }


# ---------------- 工单自动分派 ----------------
_ASSIGN_GROUPS = {
    "退款": "售后组",
    "退货": "售后组",
    "换货": "售后组",
    "价保": "售后组",
    "物流": "物流组",
    "发票": "财务组",
    "投诉": "客诉组",
}
_ASSIGNEES = {
    "售后组": ["售后组-小周", "售后组-小何"],
    "物流组": ["物流组-小陈"],
    "财务组": ["财务组-小李"],
    "客诉组": ["客诉组-小赵"],
}


def _auto_assign(db: Session, type_: str) -> str:
    """按工单类型分到对应组，组内轮询。"""
    group = _ASSIGN_GROUPS.get(type_, "售后组")
    members = _ASSIGNEES.get(group, ["售后组-小周"])
    idx = db.scalar(select(func.count(Ticket.id))) or 0
    return members[idx % len(members)]


# ---------------- 工单 ----------------
def create_ticket(db: Session, order_no: str, type_: str, reason: str,
                  description: str, source: str = "用户自助",
                  user_id: int | None = None) -> dict:
    order = db.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        raise ValueError(f"订单不存在: {order_no}")
    if user_id is not None and order.user_id != user_id:
        raise ValueError("无权对该订单发起售后")
    if order.status == "已退款":
        raise ValueError("该订单已退款，不能重复申请售后")

    seq = (db.scalar(select(func.count(Ticket.id))) or 0) + 1
    assignee = _auto_assign(db, type_)
    ticket = Ticket(
        ticket_no=f"TK{datetime.now():%Y%m%d}{seq:04d}",
        order_id=order.id, user_id=order.user_id,
        type=type_, reason=reason, description=description,
        expect_amount=order.amount, status="待审核", source=source,
        assignee=assignee,
    )
    db.add(ticket)
    db.flush()
    db.add(TicketEvent(ticket_id=ticket.id, status="待审核",
                       note=f"用户提交售后申请，自动分派给 {assignee}", operator="系统"))
    db.flush()

    # 满足规则就自动办结，办不了保持待审核（转人工）
    auto = None
    if conf.AUTO_ENABLED:
        try:
            auto = auto_process_ticket(db, ticket.ticket_no)
        except Exception as e:                       # noqa: BLE001
            logger.warning(f"自动处理失败，转人工：{e}")
            auto = {"handled": False, "reason": "自动处理异常，已转人工", "ticket_no": ticket.ticket_no}

    data = _ticket_dict(ticket, with_events=True)
    if auto is not None:
        data["auto"] = auto
    return data


def list_tickets(db: Session, status: str | None = None, user_id: int | None = None,
                 limit: int = 50) -> list[dict]:
    stmt = select(Ticket).order_by(Ticket.created_at.desc()).limit(limit)
    if user_id is not None:
        stmt = select(Ticket).where(Ticket.user_id == user_id).order_by(Ticket.created_at.desc()).limit(limit)
    if status and status != "全部":
        stmt = select(Ticket).where(Ticket.status == status).order_by(Ticket.created_at.desc()).limit(limit)
        if user_id is not None:
            stmt = select(Ticket).where(Ticket.user_id == user_id, Ticket.status == status) \
                .order_by(Ticket.created_at.desc()).limit(limit)
    tickets = list(db.scalars(stmt))
    result = []
    for t in tickets:
        order = db.get(Order, t.order_id)
        result.append(_ticket_dict(t, order=order))
    return result


def get_ticket(db: Session, ticket_no: str, user_id: int | None = None) -> dict | None:
    t = db.scalar(select(Ticket).where(Ticket.ticket_no == ticket_no))
    if not t:
        return None
    if user_id is not None and t.user_id != user_id:
        return None
    order = db.get(Order, t.order_id)
    return _ticket_dict(t, order=order, with_events=True)


def advance_ticket(db: Session, ticket_no: str, action: str, note: str = "",
                   operator: str = "客服") -> dict:
    t = db.scalar(select(Ticket).where(Ticket.ticket_no == ticket_no))
    if not t:
        raise ValueError(f"工单不存在: {ticket_no}")
    trans = TRANSITIONS.get(t.status, {})
    if action not in trans:
        raise ValueError(f"当前状态「{t.status}」不支持操作「{action}」")

    next_status, default_note = trans[action]
    # 只有退款/退货/价保类工单完成时才走支付退款，且避免重复退款
    refund_info = None
    if next_status == "已完成" and t.type in ("退款", "退货", "价保"):
        order = db.get(Order, t.order_id)
        if order is None:
            raise ValueError("工单关联的订单不存在")
        existing = db.scalar(select(RefundRecord).where(RefundRecord.ticket_id == t.id))
        if existing is None:
            try:
                result = payment_api.get_provider().refund(order.order_no, t.expect_amount)
                db.add(RefundRecord(
                    ticket_id=t.id, order_no=order.order_no,
                    amount=result.get("amount", t.expect_amount),
                    channel=result.get("channel", "mock"),
                    transaction_id=result.get("transaction_id", ""),
                    status=result.get("status", "success"),
                ))
                refund_info = result
            except Exception as e:                       # noqa: BLE001
                db.add(RefundRecord(
                    ticket_id=t.id, order_no=order.order_no, amount=t.expect_amount,
                    channel="unknown", transaction_id="", status="failed",
                ))
                raise ValueError(f"退款失败：{e}")

    t.status = next_status
    t.updated_at = datetime.now()
    if operator != "用户":
        t.assignee = t.assignee or "售后组"
    db.add(TicketEvent(ticket_id=t.id, status=next_status,
                       note=note or default_note, operator=operator))
    # 退款完成时同步订单状态
    if next_status in ("已完成", "已驳回", "已取消"):
        order = db.get(Order, t.order_id)
        if order and next_status == "已完成":
            order.status = "已退款"
    db.flush()
    order = db.get(Order, t.order_id)
    data = _ticket_dict(t, order=order, with_events=True)
    if refund_info:
        data["refund"] = refund_info
    return data


def _ticket_dict(t: Ticket, order: Order | None = None, with_events: bool = False) -> dict:
    data = {
        "ticket_no": t.ticket_no,
        "type": t.type,
        "reason": t.reason,
        "description": t.description,
        "status": t.status,
        "amount": round(t.expect_amount, 2),
        "source": t.source,
        "assignee": t.assignee or "待分配",
        "auto_handled": bool(t.auto_handled),
        "created_at": t.created_at.strftime("%Y-%m-%d %H:%M"),
        "updated_at": t.updated_at.strftime("%Y-%m-%d %H:%M"),
        "order": _order_dict(order) if order else None,
    }
    if with_events:
        data["events"] = [
            {"status": e.status, "note": e.note, "operator": e.operator,
             "created_at": e.created_at.strftime("%Y-%m-%d %H:%M")}
            for e in t.events
        ]
        data["actions"] = list(TRANSITIONS.get(t.status, {}).keys())
    return data


def auto_process_ticket(db: Session, ticket_no: str) -> dict:
    """AI 工单自动化：满足规则直接办结，办不了返回原因（转人工）。

    规则（config.ini [automation] 可调）：
    1. 退款/退货：订单未发货 且 金额 <= max_amount → 自动通过并退款；
    2. 价保：金额 <= 50 → 自动通过并退差价；
    3. 发票：自动通过并办结；
    4. 物流：自动通过并办结（真实场景可回填物流信息）；
    5. 其余（已签收的退货、大额、投诉）→ 转人工。
    """
    t = db.scalar(select(Ticket).where(Ticket.ticket_no == ticket_no))
    if t is None:
        raise ValueError(f"工单不存在: {ticket_no}")
    if t.status != "待审核":
        return {"handled": False, "reason": f"当前状态「{t.status}」不是待审核，跳过", "ticket_no": ticket_no}

    order = db.get(Order, t.order_id)
    if order is None:
        return {"handled": False, "reason": "订单不存在", "ticket_no": ticket_no}

    handled = False
    reason = ""

    if t.type in ("退款", "退货") and order.status == "待发货" \
            and t.expect_amount <= conf.AUTO_MAX_AMOUNT:
        advance_ticket(db, ticket_no, "approve", "AI 自动审核：未发货且金额在阈值内", "AI")
        advance_ticket(db, ticket_no, "refund", "AI 自动发起退款", "AI")
        advance_ticket(db, ticket_no, "refunded", "AI 自动完成退款", "AI")
        handled, reason = True, "未发货且金额在阈值内，已自动退款"
    elif t.type == "价保" and t.expect_amount <= 50:
        advance_ticket(db, ticket_no, "approve", "AI 自动审核价保", "AI")
        advance_ticket(db, ticket_no, "refund", "AI 自动退差价", "AI")
        advance_ticket(db, ticket_no, "refunded", "AI 自动完成退差价", "AI")
        handled, reason = True, "价保金额较小，已自动退差价"
    elif t.type == "发票":
        advance_ticket(db, ticket_no, "approve", "AI 自动审核开票申请", "AI")
        advance_ticket(db, ticket_no, "complete", "AI 已开具电子发票并发送", "AI")
        handled, reason = True, "发票类工单已自动办结"
    elif t.type == "物流":
        advance_ticket(db, ticket_no, "approve", "AI 自动处理物流咨询", "AI")
        advance_ticket(db, ticket_no, "complete", "AI 已回填物流轨迹", "AI")
        handled, reason = True, "物流查询已自动回复"

    if handled:
        t.auto_handled = 1
        db.add(TicketEvent(ticket_id=t.id, status=t.status,
                           note=f"AI 自动处理完成：{reason}", operator="AI"))
        db.flush()

    return {"handled": handled, "reason": reason or "不满足自动处理条件，已转人工",
            "ticket_no": ticket_no, "status": t.status}


# ---------------- 知识库 ----------------
def list_kb_docs(db: Session) -> list[dict]:
    rows = list(db.scalars(select(KbDocument).order_by(KbDocument.source)))
    return [{
        "source": d.source, "title": d.title, "chunks": d.chunks,
        "status": d.status, "version": d.version,
        "updated_at": d.updated_at.strftime("%Y-%m-%d %H:%M"),
    } for d in rows]


def kb_stats(db: Session) -> dict:
    cached = cache.get("kb:stats")
    if cached:
        return cached
    docs = list(db.scalars(select(KbDocument)))
    data = {
        "documents": len(docs),
        "chunks": sum(d.chunks for d in docs),
        "faqs": db.scalar(select(func.count(Faq.id))) or 0,
        "last_build": max((d.updated_at for d in docs), default=None).strftime("%Y-%m-%d %H:%M")
        if docs else None,
    }
    cache.set("kb:stats", data, ttl=60)
    return data


# ---------------- 知识库上传/删除 ----------------
UPLOAD_DIR = conf.RAW_DIR / "uploads"


def _parse_file(filename: str, data: bytes) -> tuple[str, str]:
    """把上传文件解析成 (标题, markdown 文本)。支持 txt/md/pdf/docx。"""
    import io
    from pathlib import Path as _Path

    suffix = _Path(filename).suffix.lower()
    title = _Path(filename).stem

    if suffix in (".md", ".txt"):
        text = data.decode("utf-8", errors="ignore")
        # 有 H1 就用 H1 当标题
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        return title, text

    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [p.extract_text() or "" for p in reader.pages]
        return title, f"# {title}\n\n" + "\n\n".join(pages)

    if suffix == ".docx":
        import docx  # python-docx

        d = docx.Document(io.BytesIO(data))
        paras = [p.text for p in d.paragraphs if p.text.strip()]
        return title, f"# {title}\n\n" + "\n\n".join(paras)

    raise ValueError(f"暂不支持的文件类型：{suffix}（支持 md/txt/pdf/docx）")


def save_upload(db: Session, filename: str, data: bytes) -> dict:
    """保存上传文件 → 解析成 markdown → 更新文档表 → 后台重建索引。"""
    import re

    if not data:
        raise ValueError("文件为空")
    if len(data) > 20 * 1024 * 1024:
        raise ValueError("文件不能超过 20MB")

    title, text = _parse_file(filename, data)
    safe = re.sub(r"[^\w\u4e00-\u9fa5.\-]", "_", filename)
    if not safe.lower().endswith(".md"):
        safe = re.sub(r"\.[^.]+$", "", safe) + ".md"

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / safe

    # 覆盖前先把旧版本存一份快照，支持回滚
    row = db.scalar(select(KbDocument).where(KbDocument.source == safe))
    if target.exists():
        old = target.read_text(encoding="utf-8")
        old_chunks = row.chunks if row else 0
        db.add(KbDocumentVersion(
            source=safe, version=(row.version if row else 1),
            content=old, chunks=old_chunks,
        ))

    target.write_text(text, encoding="utf-8")

    # 统计该文档的切块数
    from ingestion.chunker import build_chunks

    chunks = build_chunks(conf.RAW_DIR, conf.PARENT_SIZE, conf.CHILD_SIZE, conf.CHUNK_OVERLAP)
    count = sum(1 for c in chunks if str(c["source"]) == safe)

    if row is None:
        row = KbDocument(source=safe, version=1)
        db.add(row)
        db.add(KbDocumentVersion(source=safe, version=1, content=text, chunks=count))
    else:
        row.version = (row.version or 1) + 1
    row.title = title
    row.chunks = count
    row.status = "已索引"
    db.commit()

    cache.clear_prefix("kb:")
    rebuild_kb_async()
    return {"source": safe, "title": title, "chunks": count,
            "status": row.status, "version": row.version}


def delete_kb_doc(db: Session, source: str) -> bool:
    """删除文档（原始目录或上传目录），并后台重建索引。"""
    if "/" in source or "\\" in source or ".." in source:
        raise ValueError("非法文件名")
    removed = False
    for base in (conf.RAW_DIR, UPLOAD_DIR):
        path = base / source
        if path.exists():
            path.unlink()
            removed = True
    row = db.scalar(select(KbDocument).where(KbDocument.source == source))
    if row is not None:
        db.delete(row)
        db.commit()
        removed = True
    if removed:
        cache.clear_prefix("kb:")
        rebuild_kb_async()
    return removed


def list_versions(db: Session, source: str) -> list[dict]:
    rows = list(db.scalars(
        select(KbDocumentVersion).where(KbDocumentVersion.source == source)
        .order_by(KbDocumentVersion.version.desc())
    ))
    return [{"version": v.version, "chunks": v.chunks,
             "created_at": v.created_at.strftime("%Y-%m-%d %H:%M")} for v in rows]


def rollback_kb_doc(db: Session, source: str, version: int) -> dict:
    """把文档回滚到指定历史版本（当前版本会再存一份快照）。"""
    snap = db.scalar(select(KbDocumentVersion).where(
        KbDocumentVersion.source == source, KbDocumentVersion.version == version))
    if snap is None:
        raise ValueError("版本不存在")

    row = db.scalar(select(KbDocument).where(KbDocument.source == source))
    if row is None:
        raise ValueError("文档不存在")

    target = UPLOAD_DIR / source
    if target.exists():
        db.add(KbDocumentVersion(source=source, version=row.version,
                                 content=target.read_text(encoding="utf-8"),
                                 chunks=row.chunks))
    target.write_text(snap.content, encoding="utf-8")

    from ingestion.chunker import build_chunks

    chunks = build_chunks(conf.RAW_DIR, conf.PARENT_SIZE, conf.CHILD_SIZE, conf.CHUNK_OVERLAP)
    row.chunks = sum(1 for c in chunks if str(c["source"]) == source)
    row.version = (row.version or 1) + 1
    db.commit()
    cache.clear_prefix("kb:")
    rebuild_kb_async()
    return {"source": source, "rolled_back_to": version, "current_version": row.version}


def rebuild_kb_async() -> None:
    """后台重建索引：不阻塞接口。"""
    import os

    if os.getenv("SHOPASSIST_SKIP_REBUILD") == "1":     # 测试/CI 用
        logger.info("跳过索引重建（SHOPASSIST_SKIP_REBUILD=1）")
        return

    def _run():
        try:
            from ingestion.build_kb import main as build_main
            import sys

            old_argv = sys.argv
            sys.argv = ["build_kb", "--backend", "local"]
            try:
                build_main()
            finally:
                sys.argv = old_argv
            logger.info("知识库重建完成")
        except Exception as e:                       # noqa: BLE001
            logger.error(f"知识库重建失败: {e}")

    threading.Thread(target=_run, daemon=True).start()


# ---------------- 指标 ----------------
def metrics(db: Session) -> dict:
    today = datetime.combine(date.today(), datetime.min.time())
    conv_total = db.scalar(select(func.count(Conversation.id))) or 0
    conv_today = db.scalar(
        select(func.count(Conversation.id)).where(Conversation.created_at >= today)
    ) or 0
    avg_latency = db.scalar(select(func.avg(Conversation.latency_ms))) or 0
    ticket_total = db.scalar(select(func.count(Ticket.id))) or 0
    ticket_pending = db.scalar(
        select(func.count(Ticket.id)).where(Ticket.status.in_(["待审核", "处理中", "待寄回", "退款中"]))
    ) or 0
    resolved = db.scalar(
        select(func.count(Ticket.id)).where(Ticket.status == "已完成")
    ) or 0
    by_route = dict(db.execute(
        select(Conversation.route, func.count(Conversation.id)).group_by(Conversation.route)
    ).all())
    return {
        "conversations_total": conv_total,
        "conversations_today": conv_today,
        "avg_latency_ms": int(avg_latency),
        "tickets_total": ticket_total,
        "tickets_pending": ticket_pending,
        "resolve_rate": round(resolved / ticket_total, 3) if ticket_total else 0.0,
        "by_route": by_route,
    }


def metrics_trend(db: Session, days: int = 7) -> dict:
    """近 N 天的会话、工单、退款趋势 + 分布。"""
    today = date.today()
    series = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        start = datetime.combine(d, datetime.min.time())
        end = start + timedelta(days=1)
        conv = db.scalar(select(func.count(Conversation.id))
                         .where(Conversation.created_at >= start, Conversation.created_at < end)) or 0
        tks = db.scalar(select(func.count(Ticket.id))
                        .where(Ticket.created_at >= start, Ticket.created_at < end)) or 0
        refund = db.scalar(select(func.coalesce(func.sum(RefundRecord.amount), 0))
                           .where(RefundRecord.created_at >= start, RefundRecord.created_at < end)) or 0
        series.append({
            "date": d.strftime("%m-%d"),
            "conversations": conv,
            "tickets": tks,
            "refund_amount": round(float(refund), 2),
        })

    route_rows = db.execute(
        select(Conversation.route, func.count(Conversation.id)).group_by(Conversation.route)
    ).all()
    status_rows = db.execute(
        select(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status)
    ).all()
    return {
        "series": series,
        "route_dist": {r or "unknown": c for r, c in route_rows},
        "ticket_dist": {s: c for s, c in status_rows},
    }


def metrics_ab(db: Session) -> dict:
    """A/B 与检索模式对比：条数、平均延迟、失败率。"""
    rows = db.execute(
        select(
            Conversation.retrieval_mode, Conversation.variant,
            func.count(Conversation.id),
            func.avg(Conversation.latency_ms),
            func.sum(case((Conversation.quality == "bad", 1), else_=0)),
        ).group_by(Conversation.retrieval_mode, Conversation.variant)
    ).all()
    groups = []
    for mode, variant, cnt, avg_lat, bad in rows:
        groups.append({
            "mode": mode or "unknown",
            "variant": variant or "-",
            "count": int(cnt),
            "avg_latency_ms": int(avg_lat or 0),
            "bad": int(bad or 0),
            "bad_ratio": round((bad or 0) / cnt, 3) if cnt else 0.0,
        })
    return {"experiment_enabled": conf._getbool("experiment", "enabled", False),  # noqa: SLF001
            "groups": groups}


# ---------------- 收藏 ----------------
def add_favorite(db: Session, user_id: int, ref: str, title: str) -> dict:
    exists = db.scalar(select(Favorite).where(Favorite.user_id == user_id, Favorite.ref == ref))
    if exists is None:
        db.add(Favorite(user_id=user_id, ref=ref, title=title[:255]))
        db.commit()
    return {"ref": ref, "fav": True}


def remove_favorite(db: Session, user_id: int, ref: str) -> dict:
    n = db.query(Favorite).filter(Favorite.user_id == user_id, Favorite.ref == ref).delete()
    db.commit()
    return {"deleted": int(n), "ref": ref, "fav": False}


def list_favorites(db: Session, user_id: int) -> list[dict]:
    rows = list(db.scalars(
        select(Favorite).where(Favorite.user_id == user_id)
        .order_by(Favorite.created_at.desc())
    ))
    return [{"ref": f.ref, "title": f.title,
             "created_at": f.created_at.strftime("%m-%d %H:%M")} for f in rows]


def favorite_refs(db: Session, user_id: int) -> list[str]:
    return list(db.scalars(select(Favorite.ref).where(Favorite.user_id == user_id)))


# ---------------- 足迹与个人资料 ----------------
def add_footprint(db: Session, user_id: int, kind: str, ref: str, title: str) -> dict:
    """记录足迹：同一目标只保留最近一条，每个用户最多 50 条。"""
    if ref:
        db.query(Footprint).filter(Footprint.user_id == user_id,
                                   Footprint.ref == ref).delete()
    fp = Footprint(user_id=user_id, kind=kind, ref=ref or "", title=title[:255])
    db.add(fp)
    db.flush()

    ids = [r[0] for r in db.execute(
        select(Footprint.id).where(Footprint.user_id == user_id)
        .order_by(Footprint.created_at.desc(), Footprint.id.desc()).limit(50)
    ).all()]
    if ids:
        db.query(Footprint).filter(Footprint.user_id == user_id,
                                   Footprint.id.notin_(ids)).delete(synchronize_session=False)
    db.commit()
    return {"id": fp.id, "kind": kind, "ref": ref, "title": title}


def list_footprints(db: Session, user_id: int, limit: int = 20,
                    kind: str | None = "restaurant") -> list[dict]:
    stmt = select(Footprint).where(Footprint.user_id == user_id)
    if kind:
        stmt = stmt.where(Footprint.kind == kind)
    rows = list(db.scalars(
        stmt.order_by(Footprint.created_at.desc(), Footprint.id.desc()).limit(limit)
    ))
    return [{"id": f.id, "kind": f.kind, "ref": f.ref, "title": f.title,
             "created_at": f.created_at.strftime("%m-%d %H:%M")} for f in rows]


def clear_footprints(db: Session, user_id: int) -> int:
    n = db.query(Footprint).filter(Footprint.user_id == user_id).delete()
    db.commit()
    return int(n)


def profile_stats(db: Session, user_id: int) -> dict:
    orders = db.scalar(select(func.count(Order.id)).where(Order.user_id == user_id)) or 0
    tickets = db.scalar(select(func.count(Ticket.id)).where(Ticket.user_id == user_id)) or 0
    active = db.scalar(
        select(func.count(Ticket.id)).where(
            Ticket.user_id == user_id,
            Ticket.status.in_(["待审核", "处理中", "待寄回", "退款中"]),
        )
    ) or 0
    footprints = db.scalar(
        select(func.count(Footprint.id)).where(Footprint.user_id == user_id,
                                               Footprint.kind == "restaurant")
    ) or 0
    return {"orders": orders, "tickets": tickets, "active_tickets": active,
            "footprints": footprints}


# ---------------- 评价洞察（离线 ABSA 结果） ----------------
_insights_cache: tuple[float, dict] | None = None


def review_insights() -> dict | None:
    """读取 tools/build_review_insights.py 生成的聚合结果（毫秒级）。"""
    global _insights_cache
    path = Path(conf.DATA_DIR) / "review_insights.json"
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    if _insights_cache and _insights_cache[0] == mtime:
        return _insights_cache[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    _insights_cache = (mtime, data)
    return data


# ---------------- 会话质检 ----------------
def _quality_of(route: str, answer: str, sources: str, latency_ms: int) -> str:
    if not answer or "生成失败" in answer or "没有检索到" in answer:
        return "bad"
    if route == "policy" and (not sources or sources == "[]"):
        return "suspect"
    if latency_ms > 20000:
        return "suspect"
    return "ok"


def list_conversations(db: Session, flag: str | None = None, limit: int = 50) -> list[dict]:
    stmt = select(Conversation).order_by(Conversation.created_at.desc()).limit(limit)
    if flag and flag != "全部":
        stmt = select(Conversation).where(Conversation.quality == flag) \
            .order_by(Conversation.created_at.desc()).limit(limit)
    rows = list(db.scalars(stmt))
    return [{
        "id": c.id,
        "question": c.question,
        "answer": (c.answer or "")[:160],
        "route": c.route,
        "quality": c.quality,
        "reviewed": bool(c.reviewed),
        "review_note": c.review_note,
        "latency_ms": c.latency_ms,
        "created_at": c.created_at.strftime("%Y-%m-%d %H:%M"),
    } for c in rows]


def review_conversation(db: Session, conversation_id: int, reviewed: bool, note: str = "") -> dict:
    c = db.get(Conversation, conversation_id)
    if c is None:
        raise ValueError("会话不存在")
    c.reviewed = 1 if reviewed else 0
    c.review_note = note[:255]
    db.commit()
    return {"id": c.id, "reviewed": bool(c.reviewed), "review_note": c.review_note}


# ---------------- AI 对话（懒加载 RAG） ----------------
_assist = None
_assist_lock = threading.Lock()


def get_assist():
    """第一次对话时才加载 BGE-M3（约 20 秒），避免拖慢首页。"""
    global _assist
    if _assist is None:
        with _assist_lock:
            if _assist is None:
                logger.info("首次对话，加载 RAG 管道…")
                from qa.orchestrator import ShopAssist

                _assist = ShopAssist()
                logger.info("RAG 管道就绪")
    return _assist


def _recent_history(db: Session, session_id: str, rounds: int = 5) -> list[dict]:
    """取该会话最近 N 轮问答，喂给改写/生成做多轮记忆。"""
    if not session_id:
        return []
    rows = list(db.scalars(
        select(Conversation).where(Conversation.session_id == session_id)
        .order_by(Conversation.created_at.desc(), Conversation.id.desc()).limit(rounds)
    ))
    rows.reverse()
    return [{"question": r.question, "answer": r.answer} for r in rows]


def _pick_mode(session_id: str, mode: str | None) -> tuple[str, str]:
    """返回 (实验分组, 检索模式)。实验开启时按 session 哈希二分。"""
    if mode:
        return "", mode
    if conf._getbool("experiment", "enabled", False):      # noqa: SLF001
        a = conf._get("experiment", "variant_a", "hybrid")  # noqa: SLF001
        b = conf._get("experiment", "variant_b", "hybrid_rerank")  # noqa: SLF001
        bucket = int(hashlib.md5((session_id or "x").encode()).hexdigest(), 16) % 2
        return ("A", a) if bucket == 0 else ("B", b)
    return "", "hybrid_rerank"


def stream_chat(db: Session, question: str, session_id: str = "",
                user_id: int | None = None, mode: str | None = None,
                restaurant_id: str | None = None) -> Iterator[dict]:
    """流式对话：带多轮历史、可选 A/B 检索模式，结束后落库。"""
    assist = get_assist()
    history = _recent_history(db, session_id)
    variant, retrieval_mode = _pick_mode(session_id, mode)
    t0 = time.time()
    collected = ""
    sources: list[dict] = []
    route = "policy"

    # 流程图左上链路：缓存 → MySQL BM25 → 0.85 阈值，命中就不走 RAG
    qa_hit = None
    try:
        from backend import qa_store
        qa_hit = qa_store.lookup(db, question)
    except Exception as e:                        # noqa: BLE001
        logger.warning(f"QA 问答库查询失败，回退 RAG：{e}")

    if qa_hit:
        route = "qa"
        collected = qa_hit["answer"]
        sources = [{"title": qa_hit["question"], "source": "MySQL 问答库",
                    "section": qa_hit["category"], "score": qa_hit["score"]}]
        yield {"type": "meta", "route": "qa", "source": qa_hit["source"]}
        yield {"type": "sources", "sources": sources}
        yield {"type": "token", "content": collected}
        yield {"type": "done", "answer": collected}
    else:
        for event in assist.stream(question, history=history, session_id=session_id,
                                   retrieval_mode=retrieval_mode,
                                   restaurant_hint=restaurant_id):
            if event["type"] == "meta":
                route = event.get("route", route)
            if event["type"] == "sources":
                sources = event.get("sources", [])
            if event["type"] == "token":
                collected += event.get("content", "")
            yield event

    try:
        elapsed = int((time.time() - t0) * 1000)
        quality = _quality_of(route, collected, json.dumps(sources, ensure_ascii=False), elapsed)
        db.add(Conversation(
            session_id=session_id, user_id=user_id, question=question,
            answer=collected, route=route,
            sources=json.dumps(sources, ensure_ascii=False),
            latency_ms=elapsed, quality=quality,
            retrieval_mode=retrieval_mode, variant=variant,
        ))
        db.commit()
    except Exception as e:                            # noqa: BLE001
        db.rollback()
        logger.error(f"对话落库失败: {e}")
