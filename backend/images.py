# -*- coding: utf-8 -*-
"""图片映射：data/images.json 由 tools/fetch_images.py 生成（Wikimedia Commons 授权图）。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "data" / "images.json"


@lru_cache(maxsize=1)
def _data() -> dict:
    if not PATH.exists():
        return {"items": {}, "dishes": {}}
    try:
        return json.loads(PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"items": {}, "dishes": {}}


def item_image(name: str) -> str | None:
    return (_data().get("items") or {}).get(name)


def dish_image(name: str) -> str | None:
    return (_data().get("dishes") or {}).get(name)
