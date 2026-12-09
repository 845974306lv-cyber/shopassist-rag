# -*- coding: utf-8 -*-
"""缓存层：优先 Redis，连不上自动退化成进程内 TTL 缓存。

用途：首页聚合数据、FAQ 列表、知识库统计这些「读多写少」的接口。
不缓存对话和工单，避免数据不一致。
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from base import Config, logger

conf = Config()
_lock = threading.Lock()
_memory: dict[str, tuple[float, str]] = {}          # key -> (expire_at, json)
_client = None
_init_done = False


def _redis():
    """懒连接 Redis；失败返回 None（只尝试一次）。"""
    global _client, _init_done
    if _init_done:
        return _client
    _init_done = True
    if not conf.REDIS_ENABLED:
        return None
    try:
        import redis

        client = redis.Redis(
            host=conf.REDIS_HOST, port=conf.REDIS_PORT,
            password=conf.REDIS_PASSWORD or None, db=conf.REDIS_DB,
            decode_responses=True, socket_connect_timeout=1.5,
        )
        client.ping()
        _client = client
        logger.info("Redis 缓存已连接")
    except Exception as e:                          # noqa: BLE001
        logger.warning(f"Redis 不可用，使用进程内缓存：{e}")
        _client = None
    return _client


def get(key: str) -> Any | None:
    client = _redis()
    if client is not None:
        try:
            raw = client.get(key)
            return json.loads(raw) if raw else None
        except Exception:                            # noqa: BLE001
            return None

    with _lock:
        item = _memory.get(key)
        if not item:
            return None
        expire_at, raw = item
        if expire_at < time.time():
            _memory.pop(key, None)
            return None
        return json.loads(raw)


def set(key: str, value: Any, ttl: int = 60) -> None:
    raw = json.dumps(value, ensure_ascii=False)
    client = _redis()
    if client is not None:
        try:
            client.setex(key, ttl, raw)
            return
        except Exception:                            # noqa: BLE001
            pass

    with _lock:
        _memory[key] = (time.time() + ttl, raw)


def delete(key: str) -> None:
    client = _redis()
    if client is not None:
        try:
            client.delete(key)
        except Exception:                            # noqa: BLE001
            pass
    with _lock:
        _memory.pop(key, None)


def clear_prefix(prefix: str) -> None:
    """按前缀清理（重建索引后调用）。"""
    client = _redis()
    if client is not None:
        try:
            for k in client.scan_iter(match=f"{prefix}*"):
                client.delete(k)
        except Exception:                            # noqa: BLE001
            pass
    with _lock:
        for k in [k for k in _memory if k.startswith(prefix)]:
            _memory.pop(k, None)
