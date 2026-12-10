# -*- coding: utf-8 -*-
"""餐厅发现：列表、筛选、详情、推荐、附近停车。

数据来自 data/restaurants.json（由 tools/build_restaurants.py 生成）。
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Iterable

from base import Config

conf = Config()
_cache: tuple[float, dict] | None = None


def load_data() -> dict:
    global _cache
    path = Path(conf.DATA_DIR) / "restaurants.json"
    if not path.exists():
        return {"meta": {}, "restaurants": []}
    mtime = path.stat().st_mtime
    if _cache and _cache[0] == mtime:
        return _cache[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    _cache = (mtime, data)
    return data


def _haversine(lat1, lng1, lat2, lng2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _parking_best(r: dict) -> dict | None:
    lots = r.get("parking") or []
    return min(lots, key=lambda x: x["distance_m"]) if lots else None


def _rate_of(r: dict, aspect: str) -> float:
    return float((r.get("aspect_rates") or {}).get(aspect, 0.5))


def recommend_score(r: dict, prefers: Iterable[str]) -> float:
    """推荐分：评分 40% + 偏好方面 40% + 停车便利 20%。"""
    rating_score = (r["rating"] - 3.5) / 1.4            # 3.5~4.9 → 0~1
    prefers = list(prefers)
    if prefers:
        pref_score = sum(_rate_of(r, p) for p in prefers) / len(prefers)
    else:
        pref_score = sum((r.get("aspect_rates") or {}).values()) / max(len(r.get("aspect_rates") or {}), 1)
    best = _parking_best(r)
    parking_score = 1.0 if best and best["distance_m"] <= 300 else (0.7 if best and best["distance_m"] <= 600 else 0.4)
    return round(0.4 * rating_score + 0.4 * pref_score + 0.2 * parking_score, 4)


def _summary(r: dict, prefers: Iterable[str]) -> dict:
    from backend.images import dish_image

    best = _parking_best(r)
    reasons = []
    for p in prefers:
        if _rate_of(r, p) >= 0.7:
            reasons.append(f"{p}好评率 {round(_rate_of(r, p) * 100)}%")
    if best and best["distance_m"] <= 500:
        reasons.append(f"最近停车场 {best['distance_m']}m")
    if not reasons:
        reasons.append(f"评分 {r['rating']}")
    dishes = r.get("dishes") or []
    cover = dish_image(dishes[0]["name"]) if dishes else None
    return {
        "id": r["id"], "name": r["name"], "cuisine": r["cuisine"],
        "avg_price": r["avg_price"], "rating": r["rating"],
        "review_count": r["review_count"], "tags": r["tags"],
        "address": r["address"], "lat": r["lat"], "lng": r["lng"],
        "cover": cover,
        "parking": best,
        "reasons": reasons,
    }


def list_restaurants(cuisine: str | None = None, max_price: int | None = None,
                     min_rating: float | None = None, parking_only: bool = False,
                     sort: str = "recommend", q: str | None = None,
                     prefers: list[str] | None = None) -> list[dict]:
    items = load_data()["restaurants"]
    prefers = prefers or []

    def keep(r: dict) -> bool:
        if cuisine and cuisine != "全部" and r["cuisine"] != cuisine:
            return False
        if max_price and r["avg_price"] > max_price:
            return False
        if min_rating and r["rating"] < min_rating:
            return False
        if parking_only and not (r.get("parking") and r["parking"][0]["distance_m"] <= 500):
            return False
        if q and q not in r["name"] and q not in r["cuisine"] and not any(q in t for t in r["tags"]):
            return False
        return True

    rows = [r for r in items if keep(r)]
    if sort == "rating":
        rows.sort(key=lambda r: -r["rating"])
    elif sort == "price":
        rows.sort(key=lambda r: r["avg_price"])
    elif sort == "parking":
        rows.sort(key=lambda r: (_parking_best(r) or {"distance_m": 9999})["distance_m"])
    else:
        rows.sort(key=lambda r: -recommend_score(r, prefers))
    return [_summary(r, prefers) for r in rows]


def get_restaurant(rid: str) -> dict | None:
    from backend.images import dish_image

    for r in load_data()["restaurants"]:
        if r["id"] == rid:
            best = _parking_best(r)
            dishes = []
            for d in r.get("dishes") or []:
                item = dict(d)
                item["image"] = dish_image(d["name"])
                dishes.append(item)
            return {
                **{k: r[k] for k in ("id", "name", "cuisine", "avg_price", "rating",
                                     "review_count", "address", "lat", "lng", "tags",
                                     "aspect_rates", "sample_reviews")},
                "dishes": dishes,
                "parking": r.get("parking", []),
                "best_parking": best,
            }
    return None


def review_text(r: dict) -> str:
    """规则版点评（无 LLM 时使用）。"""
    rates = r.get("aspect_rates") or {}
    top = sorted(rates.items(), key=lambda x: -x[1])[:3]
    low = sorted(rates.items())[:2]
    best = r.get("best_parking")
    parts = [f"「{r['name']}」主打{r['cuisine']}，人均 ¥{r['avg_price']}，评分 {r['rating']} 分。"]
    if top:
        parts.append("好评集中在：" + "、".join(f"{k} {int(v * 100)}%" for k, v in top) + "。")
    if low:
        parts.append("相对薄弱的是：" + "、".join(f"{k} {int(v * 100)}%" for k, v in low) + "。")
    if best:
        parts.append(f"最近停车场「{best['name']}」约 {best['distance_m']} 米，步行 {best['walk_min']} 分钟。")
    dishes = r.get("dishes") or []
    if dishes:
        parts.append("推荐菜：" + "、".join(f"{d['name']}（¥{d['price']}）" for d in dishes[:4]) + "。")
    return "".join(parts)


def recommend(prefers: list[str], top: int = 6) -> list[dict]:
    items = load_data()["restaurants"]
    scored = sorted(items, key=lambda r: -recommend_score(r, prefers))[:top]
    return [_summary(r, prefers) for r in scored]


def nearby_parking(rid: str, limit: int = 5) -> list[dict]:
    r = get_restaurant(rid)
    if not r:
        return []
    lots = r.get("parking", [])
    lots = sorted(lots, key=lambda x: x["distance_m"])[:limit]
    for lot in lots:
        lot["distance_from_restaurant_m"] = int(_haversine(r["lat"], r["lng"], lot["lat"], lot["lng"]))
    return lots


def nearby_restaurants(lat: float, lng: float, radius: int = 1000) -> list[dict]:
    """以某个坐标为中心，找半径内的餐厅，按距离排序。"""
    items = load_data()["restaurants"]
    rows = []
    for r in items:
        d = _haversine(lat, lng, r["lat"], r["lng"])
        if d <= radius:
            summary = _summary(r, [])
            summary["distance_from_point_m"] = int(d)
            rows.append((d, summary))
    rows.sort(key=lambda x: x[0])
    return [s for _, s in rows]


def route_estimate(from_lat: float, from_lng: float,
                   to_lat: float, to_lng: float) -> dict:
    """路线估算（直线距离 + 步行/骑行/驾车时间，不做真实路网）。"""
    d = _haversine(from_lat, from_lng, to_lat, to_lng)
    return {
        "distance_m": int(d),
        "walk_min": max(1, int(d / 75)),          # 75 m/min
        "bike_min": max(1, int(d / 250)),         # 15 km/h
        "drive_min": max(1, int(d / 500)),        # 30 km/h 市区
        "mode": "straight_line",
        "note": "直线距离估算，未接入真实路网",
    }


def meta() -> dict:
    return load_data().get("meta", {})
