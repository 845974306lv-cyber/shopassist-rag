# -*- coding: utf-8 -*-
"""HTTP 接口层：认证、首页、订单、工单、知识库、指标、AI 对话。

权限约定：
- user  ：只能看自己的订单/工单，能申请售后、能对话；
- agent ：客服，能看全部工单、推进流转、查知识库、看指标；
- admin ：管理员，拥有 agent 全部权限 + 重建索引。
"""
from __future__ import annotations

import json
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.models import Faq, User
from backend.security import (
    create_token, get_current_user, require_roles, verify_password,
)
from backend import services

router = APIRouter(prefix="/api")


# ---------------- 请求体 ----------------
class LoginIn(BaseModel):
    username: str
    password: str


class TicketIn(BaseModel):
    order_no: str
    type: str
    reason: str = ""
    description: str = ""
    source: str = "用户自助"


class TicketActionIn(BaseModel):
    action: str
    note: str = ""
    operator: str = "客服"


class ChatIn(BaseModel):
    query: str
    session_id: Optional[str] = None
    mode: Optional[str] = None          # dense / hybrid / hybrid_rerank，不传走实验或默认
    restaurant_id: Optional[str] = None  # 刚看过的店，"这家店" 指它


def _user_dict(u: User) -> dict:
    return {"id": u.id, "username": u.username, "name": u.name,
            "role": u.role, "level": u.level}


def _scope_id(user: User) -> int | None:
    """普通用户只看自己的数据；客服/管理员看全部。"""
    return None if user.role in ("agent", "admin") else user.id


# ---------------- 认证 ----------------
@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "用户名或密码错误")
    return {"token": create_token(user), "user": _user_dict(user)}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return _user_dict(user)


# ---------------- 首页 ----------------
@router.get("/home")
def home(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stats = services.kb_stats(db)
    m = services.metrics(db)
    faqs = list(db.scalars(select(Faq).limit(8)))
    return {
        "user": _user_dict(user),
        "banners": [
            {"title": "售后极速退款", "desc": "审核通过后最快 1 小时到账", "color": "#ff6b35"},
            {"title": "上门取件", "desc": "大件商品免费上门，无需自己寄", "color": "#1f6feb"},
        ],
        "quick_entries": [
            {"key": "refund", "name": "退款", "icon": "退"},
            {"key": "return", "name": "退货", "icon": "换"},
            {"key": "logistics", "name": "物流", "icon": "运"},
            {"key": "invoice", "name": "发票", "icon": "票"},
        ],
        "hot_questions": [{"id": f.id, "question": f.question} for f in faqs],
        "stats": {**stats, **m},
    }


@router.get("/faqs")
def list_faqs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Faq).order_by(Faq.id))
    return [{"id": f.id, "question": f.question, "answer": f.answer, "category": f.category} for f in rows]


@router.get("/review-insights")
def review_insights(user: User = Depends(get_current_user)):
    """评价洞察：来自 14 万条餐饮评论的离线 ABSA 聚合结果。"""
    data = services.review_insights()
    if not data:
        raise HTTPException(404, "评价洞察未生成，请先运行 tools/build_review_insights.py")
    return data


# ---------------- 发现 · 餐厅 ----------------
@router.get("/restaurants")
def restaurants(cuisine: str = "全部", max_price: int = 0, min_rating: float = 0,
                parking: int = 0, sort: str = "recommend", q: str = "",
                prefer: str = "", user: User = Depends(get_current_user)):
    from backend import discover

    prefers = [p for p in prefer.split(",") if p]
    rows = discover.list_restaurants(
        cuisine=cuisine, max_price=max_price or None, min_rating=min_rating or None,
        parking_only=bool(parking), sort=sort, q=q or None, prefers=prefers,
    )
    return {"meta": discover.meta(), "items": rows, "total": len(rows)}


@router.get("/restaurants/nearby")
def restaurants_nearby(lat: float, lng: float, radius: int = 1200,
                       user: User = Depends(get_current_user)):
    """区域搜索：以地图点击点为中心找餐厅。"""
    from backend import discover

    radius = max(200, min(radius, 5000))
    return {"center": {"lat": lat, "lng": lng}, "radius": radius,
            "items": discover.nearby_restaurants(lat, lng, radius)}


@router.get("/route")
def route(from_lat: float, from_lng: float, to_lat: float, to_lng: float,
          user: User = Depends(get_current_user)):
    from backend import discover

    return discover.route_estimate(from_lat, from_lng, to_lat, to_lng)


@router.get("/restaurants/{rid}")
def restaurant_detail(rid: str, user: User = Depends(get_current_user)):
    from backend import discover

    data = discover.get_restaurant(rid)
    if not data:
        raise HTTPException(404, "餐厅不存在")
    return data


@router.get("/restaurants/{rid}/parking")
def restaurant_parking(rid: str, user: User = Depends(get_current_user)):
    from backend import discover

    data = discover.get_restaurant(rid)
    if not data:
        raise HTTPException(404, "餐厅不存在")
    return {"restaurant": {"id": data["id"], "name": data["name"], "lat": data["lat"], "lng": data["lng"]},
            "parking": discover.nearby_parking(rid)}


@router.get("/restaurants/{rid}/ai-review")
def restaurant_ai_review(rid: str, user: User = Depends(get_current_user)):
    """AI 点评：有 Key 用大模型润色，没有就用规则版。"""
    from backend import discover
    from qa.generator import Generator

    data = discover.get_restaurant(rid)
    if not data:
        raise HTTPException(404, "餐厅不存在")

    base = discover.review_text(data)
    try:
        gen = Generator()
        if gen._key_ready():
            resp = gen.client.chat.completions.create(
                model=gen.conf.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "你是本地生活顾问，用 2~3 句中文点评餐厅，口语化、不夸张。"},
                    {"role": "user", "content": f"请基于这些数据点评并推荐 2 道菜：{base}"},
                ],
                temperature=0.5, max_tokens=200, timeout=30,
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                return {"restaurant": data["name"], "summary": text, "ai": True, "base": base}
    except Exception:
        pass
    return {"restaurant": data["name"], "summary": base, "ai": False, "base": base}


@router.get("/recommend")
def recommend(prefer: str = "", top: int = 6, user: User = Depends(get_current_user)):
    from backend import discover

    prefers = [p for p in prefer.split(",") if p]
    top = max(1, min(top, 20))
    return {"prefer": prefers, "items": discover.recommend(prefers, top)}


# ---------------- 订单 ----------------
@router.get("/orders")
def get_orders(status: str = "全部", limit: int = 500,
               user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    return services.list_orders(db, status, user_id=_scope_id(user),
                                limit=max(1, min(limit, 500)))


@router.get("/orders/{order_no}")
def get_order(order_no: str, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    data = services.get_order(db, order_no, user_id=_scope_id(user))
    if not data:
        raise HTTPException(404, "订单不存在")
    return data


@router.get("/orders/{order_no}/tracking")
def order_tracking(order_no: str, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    try:
        data = services.get_tracking(db, order_no, user_id=_scope_id(user))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not data:
        raise HTTPException(404, "订单不存在")
    return data


@router.get("/refunds")
def refunds(user: User = Depends(require_roles("agent", "admin")),
            db: Session = Depends(get_db)):
    return services.list_refunds(db)


# ---------------- 健康检查 / 监控 ----------------
@router.get("/health/deep")
def health_deep():
    from backend import health

    return health.deep()


@router.get("/monitor")
def monitor(user: User = Depends(require_roles("agent", "admin"))):
    from backend import monitoring

    return monitoring.snapshot()


# ---------------- 工单 ----------------
@router.post("/tickets")
def create_ticket(body: TicketIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    try:
        data = services.create_ticket(
            db, body.order_no, body.type, body.reason, body.description,
            body.source, user_id=_scope_id(user),
        )
        db.commit()
        return data
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@router.get("/tickets")
def get_tickets(status: str = "全部", user: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    return services.list_tickets(db, status, user_id=_scope_id(user))


@router.get("/tickets/{ticket_no}")
def get_ticket(ticket_no: str, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    data = services.get_ticket(db, ticket_no, user_id=_scope_id(user))
    if not data:
        raise HTTPException(404, "工单不存在")
    return data


@router.post("/tickets/{ticket_no}/action")
def ticket_action(ticket_no: str, body: TicketActionIn,
                  user: User = Depends(require_roles("agent", "admin")),
                  db: Session = Depends(get_db)):
    try:
        data = services.advance_ticket(db, ticket_no, body.action, body.note,
                                       user.name or body.operator)
        db.commit()
        return data
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))


@router.post("/tickets/{ticket_no}/auto")
def ticket_auto(ticket_no: str,
                user: User = Depends(require_roles("agent", "admin")),
                db: Session = Depends(get_db)):
    """手动触发 AI 自动处理（创建工单时也会自动跑一次）。"""
    try:
        result = services.auto_process_ticket(db, ticket_no)
        db.commit()
        return result
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))


# ---------------- 知识库（客服/管理员） ----------------
@router.get("/kb/docs")
def kb_docs(user: User = Depends(require_roles("agent", "admin")),
            db: Session = Depends(get_db)):
    return services.list_kb_docs(db)


@router.get("/kb/stats")
def kb_stat(user: User = Depends(require_roles("agent", "admin")),
            db: Session = Depends(get_db)):
    return services.kb_stats(db)


@router.post("/kb/rebuild")
def kb_rebuild(user: User = Depends(require_roles("admin"))):
    services.rebuild_kb_async()
    return {"status": "started", "message": "索引重建已在后台开始，约 30 秒后生效"}


@router.post("/kb/upload")
async def kb_upload(file: UploadFile = File(...),
                    user: User = Depends(require_roles("agent", "admin")),
                    db: Session = Depends(get_db)):
    """上传知识库文档：支持 md/txt/pdf/docx，解析后自动重建索引。"""
    data = await file.read()
    try:
        return services.save_upload(db, file.filename or "upload.md", data)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/kb/docs/{source}")
def kb_delete(source: str,
              user: User = Depends(require_roles("admin")),
              db: Session = Depends(get_db)):
    try:
        ok = services.delete_kb_doc(db, source)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(404, "文档不存在")
    return {"status": "deleted", "source": source}


@router.get("/kb/docs/{source}/versions")
def kb_versions(source: str,
                user: User = Depends(require_roles("agent", "admin")),
                db: Session = Depends(get_db)):
    return services.list_versions(db, source)


class RollbackIn(BaseModel):
    version: int


@router.post("/kb/docs/{source}/rollback")
def kb_rollback(source: str, body: RollbackIn,
                user: User = Depends(require_roles("admin")),
                db: Session = Depends(get_db)):
    try:
        return services.rollback_kb_doc(db, source, body.version)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------- 指标（客服/管理员） ----------------
@router.get("/metrics")
def metrics(user: User = Depends(require_roles("agent", "admin")),
            db: Session = Depends(get_db)):
    return services.metrics(db)


@router.get("/metrics/trend")
def metrics_trend(days: int = 7,
                  user: User = Depends(require_roles("agent", "admin")),
                  db: Session = Depends(get_db)):
    days = max(1, min(days, 30))
    return services.metrics_trend(db, days)


@router.get("/metrics/ab")
def metrics_ab(user: User = Depends(require_roles("agent", "admin")),
               db: Session = Depends(get_db)):
    return services.metrics_ab(db)


# ---------------- 会话质检 ----------------
class ReviewIn(BaseModel):
    reviewed: bool = True
    note: str = ""


@router.get("/conversations")
def conversations(flag: str = "全部", limit: int = 50,
                  user: User = Depends(require_roles("agent", "admin")),
                  db: Session = Depends(get_db)):
    return services.list_conversations(db, flag, limit)


@router.post("/conversations/{conversation_id}/review")
def review(conversation_id: int, body: ReviewIn,
           user: User = Depends(require_roles("agent", "admin")),
           db: Session = Depends(get_db)):
    try:
        return services.review_conversation(db, conversation_id, body.reviewed, body.note)
    except ValueError as e:
        raise HTTPException(404, str(e))


# ---------------- 告警 ----------------
@router.get("/alerts")
def alerts(user: User = Depends(require_roles("agent", "admin")),
           db: Session = Depends(get_db)):
    from backend import alerting

    return alerting.evaluate(db)


@router.post("/alerts/check")
def alerts_check(user: User = Depends(require_roles("admin")),
                 db: Session = Depends(get_db)):
    from backend import alerting

    return alerting.check_and_notify(db)


# ---------------- 收藏 ----------------
class FavIn(BaseModel):
    ref: str
    title: str = ""


@router.get("/favorites")
def get_favorites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"items": services.list_favorites(db, user.id),
            "refs": services.favorite_refs(db, user.id)}


@router.post("/favorites")
def add_fav(body: FavIn, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    return services.add_favorite(db, user.id, body.ref, body.title)


@router.delete("/favorites/{ref}")
def del_fav(ref: str, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    return services.remove_favorite(db, user.id, ref)


# ---------------- 足迹 / 个人资料 ----------------
class FootprintIn(BaseModel):
    kind: str = "restaurant"
    ref: str = ""
    title: str


@router.post("/footprints")
def add_footprint(body: FootprintIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    return services.add_footprint(db, user.id, body.kind, body.ref, body.title)


@router.get("/footprints")
def get_footprints(limit: int = 20, kind: str = "restaurant",
                   user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """浏览足迹：默认只看店铺（kind=restaurant），传 kind=question 看提问记录。"""
    return services.list_footprints(db, user.id, max(1, min(limit, 50)), kind or None)


@router.delete("/footprints")
def delete_footprints(user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    return {"deleted": services.clear_footprints(db, user.id)}


@router.get("/profile")
def profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"user": _user_dict(user), "stats": services.profile_stats(db, user.id)}


# ---------------- AI 对话（登录用户） ----------------
@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(get_current_user),
         db: Session = Depends(get_db)):
    session_id = body.session_id or str(uuid.uuid4())

    def gen():
        try:
            for event in services.stream_chat(db, body.query, session_id=session_id,
                                              user_id=user.id, mode=body.mode,
                                              restaurant_id=body.restaurant_id):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as e:                       # noqa: BLE001
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'session', 'session_id': session_id}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
