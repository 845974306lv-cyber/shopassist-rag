# -*- coding: utf-8 -*-
"""健康检查：数据库、缓存、向量索引、LLM 配置、外部适配器。

/health 只返回进程存活（供容器探针）；
/api/health/deep 返回各依赖状态（供监控大盘/人工排查）。
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from base import Config
from backend import cache
from backend.db import SessionLocal
from backend.integrations import logistics as logistics_api
from backend.integrations import payment as payment_api

conf = Config()


def _check_db() -> dict:
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        return {"name": "数据库", "ok": True, "detail": "连接正常"}
    except Exception as e:                       # noqa: BLE001
        return {"name": "数据库", "ok": False, "detail": str(e)[:120]}


def _check_cache() -> dict:
    try:
        cache.set("health:ping", 1, ttl=5)
        ok = cache.get("health:ping") == 1
        return {"name": "缓存", "ok": ok, "detail": "Redis/内存可用" if ok else "读写失败"}
    except Exception as e:                       # noqa: BLE001
        return {"name": "缓存", "ok": False, "detail": str(e)[:120]}


def _check_index() -> dict:
    dense = Path(conf.DATA_DIR) / "index" / "dense.npy"
    meta = Path(conf.DATA_DIR) / "index" / "meta.jsonl"
    ok = dense.exists() and meta.exists()
    size = dense.stat().st_size // 1024 if dense.exists() else 0
    return {"name": "向量索引", "ok": ok,
            "detail": f"本地索引 {size} KB" if ok else "索引文件缺失，请重建"}


def _check_llm() -> dict:
    key = conf.LLM_API_KEY or ""
    ok = bool(key) and "请填写" not in key
    return {"name": "大模型", "ok": ok,
            "detail": f"{conf.LLM_MODEL} 已配置" if ok else "未配置 api_key，仅能走闲聊/订单"}


def _check_integrations() -> dict:
    return {
        "name": "外部适配",
        "ok": True,
        "detail": f"物流={logistics_api.get_provider().name}，支付={payment_api.get_provider().name}",
    }


def deep() -> dict:
    checks = [_check_db(), _check_cache(), _check_index(), _check_llm(), _check_integrations()]
    return {
        "status": "ok" if all(c["ok"] for c in checks) else "degraded",
        "checks": checks,
    }
