# -*- coding: utf-8 -*-
"""MySQL 高频问答库：Redis 缓存 → BM25 检索 → 相似度阈值 0.85。

对应流程图左下角那条链路：
    用户 query → 缓存查询 → 命中返回
                       → 未命中：BM25 检索 MySQL → score > 0.85 → 模板回答
                                                      → 否则进入 RAG
"""
from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher
from typing import Optional

import jieba
import rank_bm25
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import cache
from backend.models import QaPair
from base import logger

_lock = {"bm25": None, "rows": None, "size": 0}
THRESHOLD = 0.85
CACHE_TTL = 3600


def _norm(text: str) -> str:
    return re.sub(r"[\s，。？！、,.?!:：；;（）()【】\[\]]", "", text or "")


def _tokens(text: str) -> list[str]:
    return [t for t in jieba.cut(_norm(text)) if t.strip()]


def _ensure_index(db: Session) -> None:
    size = db.scalar(select(QaPair.id).order_by(QaPair.id.desc()).limit(1)) or 0
    if _lock["bm25"] is not None and _lock["size"] >= size:
        return
    rows = list(db.scalars(select(QaPair)))
    corpus = [_tokens(r.question) for r in rows]
    _lock["bm25"] = rank_bm25.BM25Okapi(corpus)
    _lock["rows"] = rows
    _lock["size"] = len(rows)
    logger.info(f"QA BM25 索引构建完成：{len(rows)} 条")


def lookup(db: Session, query: str, threshold: float = THRESHOLD) -> Optional[dict]:
    """返回命中的问答；未命中的返回 None（交给 RAG）。"""
    q = (query or "").strip()
    if len(q) < 2:
        return None

    key = "qa:" + hashlib.md5(q.encode("utf-8")).hexdigest()
    cached = cache.get(key)
    if cached:
        cached["source"] = "redis"
        return cached

    try:
        _ensure_index(db)
    except Exception as e:                        # noqa: BLE001
        logger.warning(f"QA 索引构建失败，跳过 MySQL 问答：{e}")
        return None
    if not _lock["bm25"] or not _lock["rows"]:
        return None

    tokens = _tokens(q)
    scores = _lock["bm25"].get_scores(tokens)
    idx = max(range(len(scores)), key=lambda i: scores[i])
    raw = float(scores[idx])
    bm25_norm = raw / (raw + 3.0)                # 归一到 0~1
    row: QaPair = _lock["rows"][idx]
    char_sim = SequenceMatcher(None, _norm(q), _norm(row.question)).ratio()
    score = max(bm25_norm, char_sim)

    if score < threshold:
        return None

    result = {
        "answer": row.answer,
        "question": row.question,
        "category": row.category,
        "score": round(score, 4),
        "source": "mysql",
    }
    cache.set(key, result, ttl=CACHE_TTL)
    try:
        row.hit_count = (row.hit_count or 0) + 1
        db.commit()
    except Exception:                            # noqa: BLE001
        db.rollback()
    return result


def stats(db: Session) -> dict:
    total = db.scalar(select(QaPair.id).order_by(QaPair.id.desc()).limit(1)) or 0
    return {"qa_total": total, "cached": _lock["size"]}
