# -*- coding: utf-8 -*-
"""生活服务意图：问餐厅、停车、吃什么时，用餐厅数据回答，而不是售后政策库。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "restaurants.json"

SYSTEM_PROMPT = (
    "你是本地生活顾问，帮用户选餐厅、看评价、找停车。回答要求：\n"
    "1. 只依据【餐厅资料】回答，没有的信息不要编造；\n"
    "2. 结合好评率、人均、停车距离给出具体建议，说清楚“适合谁、为什么”；\n"
    "3. 涉及数字必须与资料一致；\n"
    "4. 用简洁口语化的中文，分点说明，不要超过 5 点；\n"
    "5. 如果资料不足以回答，直接说还缺什么信息。"
)

LIFE_KEYWORDS = re.compile(
    r"餐厅|饭店|馆子|这家店|这个店|店铺|吃什么|吃啥|聚餐|探店|"
    r"停车|车位|停车场|口味|好吃|难吃|人均|评分|评价|"
    r"火锅|咖啡|日料|粤菜|杭帮菜|西餐|面馆|烧烤|东南亚|奶茶|茶饮|快餐|海鲜"
)
RECOMMEND_KEYWORDS = re.compile(r"推荐|哪家|附近|适合|帮我选|吃什么|吃啥")
THIS_SHOP = re.compile(r"这家店|这个店|该店|这家餐厅|它家")

# 偏好关键词 → 20 维方面名
PREF_MAP = {
    "停车": "停车方便", "车位": "停车方便",
    "好吃": "口感", "口味": "口感", "味道": "口感",
    "便宜": "性价比", "性价比": "性价比", "实惠": "性价比",
    "服务": "服务态度", "态度": "服务态度",
    "干净": "卫生", "卫生": "卫生",
    "环境": "装修", "装修": "装修",
    "快": "上菜速度", "上菜": "上菜速度",
    "安静": "嘈杂", "吵": "嘈杂",
}

_cache: tuple[float, list] | None = None


def load_restaurants() -> list[dict]:
    global _cache
    if not DATA.exists():
        return []
    mtime = DATA.stat().st_mtime
    if _cache and _cache[0] == mtime:
        return _cache[1]
    data = json.loads(DATA.read_text(encoding="utf-8"))
    items = data.get("restaurants", [])
    _cache = (mtime, items)
    return items


def is_life_query(query: str) -> bool:
    q = (query or "").strip()
    if not q:
        return False
    if LIFE_KEYWORDS.search(q):
        return True
    # 直接命中店名
    low = q.lower()
    return any(r["name"].lower() in low for r in load_restaurants())


def wants_recommend(query: str) -> bool:
    return bool(RECOMMEND_KEYWORDS.search(query or ""))


def refers_to_this(query: str) -> bool:
    return bool(THIS_SHOP.search(query or "")) and "哪" not in (query or "")


def prefs_from(query: str) -> list[str]:
    return [aspect for kw, aspect in PREF_MAP.items() if kw in (query or "")]


def find_restaurant(query: str) -> Optional[dict]:
    """按店名/菜系/标签匹配一家餐厅。"""
    q = (query or "").strip().lower()
    items = load_restaurants()
    # 1. 店名完整包含（取最长匹配，避免 "Green Tea" 命中多个）
    hits = [r for r in items if r["name"].lower() in q]
    if hits:
        return max(hits, key=lambda r: len(r["name"]))
    # 2. 店名关键词（去掉空格/连字符后包含）
    compact = re.sub(r"[\s\-_·]", "", q)
    for r in items:
        name = re.sub(r"[\s\-_·]", "", r["name"].lower())
        if name and name in compact:
            return r
    return None


def by_id(rid: str) -> Optional[dict]:
    for r in load_restaurants():
        if r["id"] == rid:
            return r
    return None


def recommend(prefs: list[str], top: int = 3) -> list[dict]:
    items = load_restaurants()
    if not items:
        return []

    def score(r: dict) -> float:
        rates = r.get("aspect_rates") or {}
        pref = sum(rates.get(p, 0.5) for p in prefs) / len(prefs) if prefs else 0.7
        best = (r.get("parking") or [{"distance_m": 9999}])[0]["distance_m"]
        park = 1.0 if best <= 300 else (0.7 if best <= 600 else 0.4)
        return 0.45 * pref + 0.35 * (r["rating"] / 5.0) + 0.2 * park

    return sorted(items, key=score, reverse=True)[:top]


def context(r: dict) -> str:
    rates = r.get("aspect_rates") or {}
    top = sorted(rates.items(), key=lambda x: -x[1])[:4]
    low = sorted(rates.items())[:2]
    best = (r.get("parking") or [None])[0]
    dishes = "、".join(f"{d['name']}（¥{d['price']}）" for d in (r.get("dishes") or [])[:4])
    reviews = "；".join((r.get("sample_reviews") or [])[:2])
    lines = [
        f"【餐厅】{r['name']}",
        f"【菜系】{r['cuisine']}　【人均】¥{r['avg_price']}　【评分】{r['rating']}　【地址】{r['address']}",
        "【好评】" + "、".join(f"{k} {int(v * 100)}%" for k, v in top),
        "【相对薄弱】" + "、".join(f"{k} {int(v * 100)}%" for k, v in low),
    ]
    if best:
        lines.append(f"【停车】{best['name']} 约 {best['distance_m']} 米，步行 {best['walk_min']} 分钟，"
                     + ("免费" if best.get("free") else f"¥{best.get('price_per_hour', 0)}/小时"))
    if dishes:
        lines.append(f"【推荐菜】{dishes}")
    if reviews:
        lines.append(f"【示例评论】{reviews}")
    return "\n".join(lines)


def recommend_context(prefs: list[str], top: int = 3) -> tuple[str, list[dict]]:
    recs = recommend(prefs, top)
    return "\n\n".join(context(r) for r in recs), recs
