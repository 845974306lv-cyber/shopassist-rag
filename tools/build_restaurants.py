# -*- coding: utf-8 -*-
"""用真实 OSM POI 生成餐厅数据（data/restaurants.json）。

数据来源：
- 餐厅名称/坐标：data/osm_pois.json（OpenStreetMap Nominatim，ODbL）
- 20 维情感画像：data/review_insights.json（ABSA 聚合）
- 示例评论：AI Challenger 餐饮评论语料（页面标注“非本店真实评论”）
- 停车场：按餐厅坐标向东侧偏移生成（演示用，非真实停车场数据）

替换真实停车场时，只需把 build_parking 换成 OSM amenity=parking 查询结果。
"""
from __future__ import annotations

import csv
import json
import random
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "restaurants.json"
POIS = ROOT / "data" / "osm_pois.json"
AMAP = ROOT / "data" / "amap_pois.json"
GEO = ROOT / "data" / "geocoded.json"
INSIGHTS = ROOT / "data" / "review_insights.json"
CORPUS = Path(r"C:\Users\86132\Documents\deepseek-harness\default-workspace\ai_challenger_asap_140k\data\test.csv")

random.seed(2026)

CUISINE_PRICE = {
    "杭帮菜": 88, "火锅": 120, "日料": 160, "粤菜": 110, "咖啡": 38,
    "茶饮": 22, "面食": 35, "西北菜": 70, "快餐": 30, "海鲜": 110,
    "创意菜": 220, "小吃": 25, "综合": 80, "西餐": 150, "东南亚": 100, "烧烤": 90,
}

DISHES = {
    "杭帮菜": [("东坡肉", 58), ("龙井虾仁", 88), ("西湖醋鱼", 68), ("叫花鸡", 128)],
    "火锅": [("牛油锅底", 68), ("毛肚", 48), ("鸭肠", 38), ("虾滑", 42)],
    "日料": [("豚骨拉面", 48), ("三文鱼刺身", 78), ("寿司拼盘", 98)],
    "粤菜": [("虾饺皇", 32), ("烧鹅", 68), ("流沙包", 22)],
    "咖啡": [("拿铁", 32), ("美式", 25), ("可颂", 18)],
    "茶饮": [("幽兰拿铁", 18), ("芝士葡萄", 22), ("多肉葡萄", 24)],
    "面食": [("虾爆鳝面", 42), ("片儿川", 22), ("腰花面", 28)],
    "西北菜": [("大盘鸡", 88), ("羊肉串", 6), ("莜面", 28)],
    "快餐": [("香辣鸡腿堡", 20), ("薯条", 12), ("可乐", 8)],
    "海鲜": [("肉蟹煲", 128), ("明虾", 68), ("花蛤", 32)],
    "创意菜": [("龙井茶香鸡", 88), ("桂花糖藕", 38), ("宋嫂鱼羹", 48)],
    "小吃": [("葱包桧", 12), ("定胜糕", 15), ("片儿川", 22)],
    "综合": [("招牌炒饭", 32), ("时令蔬菜", 28), ("例汤", 18)],
    "西餐": [("玛格丽特披萨", 68), ("奶油培根意面", 58), ("牛排", 128)],
    "东南亚": [("冬阴功汤", 48), ("越南河粉", 38), ("泰式炒河粉", 42)],
    "烧烤": [("羊肉串", 6), ("烤茄子", 18), ("烤生蚝", 12)],
}

PARKING_NAMES = ["湖滨", "延安路", "解百", "嘉里", "西湖", "武林", "平海路"]
PARKING_TYPES = ["地下停车场", "公共停车库", "立体车库", "P+R 停车场"]

# OSM 里很多店没有菜系标签，按顺序轮转补一个，保证品类分布
FALLBACK_CUISINES = ["杭帮菜", "粤菜", "西餐", "海鲜", "面食", "快餐", "咖啡", "烧烤"]


def load_base_rates() -> dict[str, float]:
    if INSIGHTS.exists():
        data = json.loads(INSIGHTS.read_text(encoding="utf-8"))
        return {a["name_cn"]: a["positive_rate"] for a in data["aspects"]}
    return {}


def load_reviews(limit: int = 300) -> list[str]:
    if not CORPUS.exists():
        return []
    texts = []
    with CORPUS.open(encoding="utf-8", errors="ignore") as f:
        for row in csv.DictReader(f):
            t = (row.get("text") or "").strip()
            if 20 <= len(t) <= 120:
                texts.append(t)
            if len(texts) >= limit:
                break
    return texts


def guess_cuisine(name: str, fallback: str) -> str:
    n = name
    if "Green Tea" in n or "绿茶" in n:
        return "杭帮菜"
    rules = [
        (("火锅", "Hotpot", "hotpot", "Steamboat"), "火锅"),
        (("咖啡", "coffee", "Coffee", "café", "Café", "brunch", "Brunch"), "咖啡"),
        (("寿司", "拉面", "Sushi", "Japanese", "Ramen"), "日料"),
        (("Pizza", "Pasta", "Osteria", "Italian", "牛排", "Steak"), "西餐"),
        (("Thai", "Vietnamese", "Pho", "东南亚", "印度", "Indian"), "东南亚"),
        (("Dumpling", "Noodle", "面", "粉"), "面食"),
        (("BBQ", "Grill", "烧烤", "串", "烤肉", "炭火"), "烧烤"),
        (("茶", "Tea", "奶茶"), "茶饮"),
        (("粤", "港式", "点心", "Cantonese"), "粤菜"),
        (("KFC", "肯德基", "麦当劳", "汉堡", "Burger", "McDonald"), "快餐"),
        (("海鲜", "蟹", "Seafood"), "海鲜"),
    ]
    low = n.lower()
    for keys, cuisine in rules:
        if any(k.lower() in low for k in keys):
            return cuisine
    return fallback if fallback in CUISINE_PRICE else "综合"


def build_parking(lat: float, lng: float, idx: int) -> list[dict]:
    """向东/北偏移生成停车场，尽量避免落进湖面。"""
    lots = []
    for k in range(random.choice([2, 2, 3])):
        dlat = random.uniform(0.0008, 0.0035)
        dlng = random.uniform(0.0018, 0.0055)      # 一律往东（城市方向）
        free = random.random() < 0.22
        lots.append({
            "id": f"P{idx:02d}{k + 1}",
            "name": random.choice(PARKING_NAMES) + random.choice(PARKING_TYPES),
            "lat": round(lat + dlat, 6),
            "lng": round(lng + dlng, 6),
            "distance_m": int((dlat ** 2 + dlng ** 2) ** 0.5 * 111000),
            "walk_min": max(1, int((dlat ** 2 + dlng ** 2) ** 0.5 * 111000 / 75)),
            "free": free,
            "price_per_hour": 0 if free else random.choice([5, 6, 8, 10]),
            "total_spots": random.choice([80, 120, 200, 350, 500]),
        })
    lots.sort(key=lambda x: x["distance_m"])
    return lots


def collect_pois() -> list[dict]:
    """优先用高德 POI（真实店名/评分/人均），没有就退回 OSM。"""
    if AMAP.exists():
        amap = json.loads(AMAP.read_text(encoding="utf-8")).get("items", [])
        if len(amap) >= 10:
            print(f"数据源：高德 POI（{len(amap)} 家）")
            return amap
    print("数据源：OSM（未找到 amap_pois.json，运行 tools/fetch_amap_pois.py 可换成高德）")
    items = []
    if POIS.exists():
        items.extend(json.loads(POIS.read_text(encoding="utf-8")).get("items", []))
    if GEO.exists():
        geo = json.loads(GEO.read_text(encoding="utf-8"))
        for q, g in geo.items():
            items.append({"name": g["name"], "lat": g["lat"], "lng": g["lng"],
                          "cuisine": "综合", "address": g.get("display_name", "")})
    # 去重（按名称+坐标 4 位）
    seen = set()
    uniq = []
    for it in items:
        key = (it["name"], round(it["lat"], 4), round(it["lng"], 4))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    return uniq


def main() -> None:
    base = load_base_rates()
    reviews = load_reviews()
    pois = collect_pois()
    if not pois:
        raise SystemExit("没有 POI 数据，请先运行 tools/fetch_osm_pois.py")

    # 高德关键词 → 项目菜系
    ALIAS = {"餐厅": "综合", "面馆": "面食", "茶饮": "茶饮", "快餐": "快餐",
             "咖啡": "咖啡", "火锅": "火锅", "日料": "日料", "粤菜": "粤菜",
             "烧烤": "烧烤", "西餐": "西餐", "海鲜": "海鲜", "杭帮菜": "杭帮菜"}
    for p in pois:
        p["cuisine"] = ALIAS.get(p.get("cuisine", ""), p.get("cuisine", "综合"))

    # 数量控制 + 按菜系分层抽样，避免前 N 条全是同一类
    MAX_N = 60
    if len(pois) > MAX_N:
        buckets: dict[str, list[dict]] = {}
        for p in pois:
            buckets.setdefault(p.get("cuisine", "综合"), []).append(p)
        picked: list[dict] = []
        while len(picked) < MAX_N and any(buckets.values()):
            for c in list(buckets):
                if buckets[c] and len(picked) < MAX_N:
                    picked.append(buckets[c].pop(0))
        pois = picked

    restaurants = []
    for i, poi in enumerate(pois, start=1):
        cuisine = guess_cuisine(poi["name"], poi.get("cuisine", "综合"))
        if cuisine == "综合" and poi.get("cuisine") in CUISINE_PRICE:
            cuisine = poi["cuisine"]            # 高德关键词本身就是菜系
        if cuisine == "综合":
            cuisine = FALLBACK_CUISINES[(i - 1) % len(FALLBACK_CUISINES)]
        price = int(poi.get("cost") or (CUISINE_PRICE.get(cuisine, 80) * random.uniform(0.8, 1.25)))

        aspects = {}
        for aspect, rate in base.items():
            jitter = random.uniform(-0.14, 0.14)
            aspects[aspect] = round(min(0.97, max(0.05, rate + jitter)), 3)
        avg_pos = sum(aspects.values()) / max(len(aspects), 1)
        if poi.get("rating"):                       # 高德真实评分
            rating = round(min(5.0, max(3.0, float(poi["rating"]))), 1)
        else:
            rating = round(min(4.9, max(3.4, 3.2 + avg_pos * 2.2 + random.uniform(-0.3, 0.3))), 1)

        dishes = [{"name": n, "price": p} for n, p in DISHES.get(cuisine, DISHES["综合"])]
        restaurants.append({
            "id": f"R{i:02d}",
            "name": poi["name"],
            "cuisine": cuisine,
            "avg_price": price,
            "rating": rating,
            "review_count": random.randint(80, 6800),
            "address": ("杭州市" + (poi.get("address") or "西湖区"))[:80],
            "lat": round(poi["lat"], 6),
            "lng": round(poi["lng"], 6),
            "tags": [cuisine, random.choice(["地铁旁", "老字号", "网红", "排队", "适合聚餐", "环境好"])],
            "source": poi.get("source", "osm"),
            "aspect_rates": aspects,
            "parking": build_parking(poi["lat"], poi["lng"], i),
            "dishes": dishes,
            "sample_reviews": random.sample(reviews, min(3, len(reviews))) if reviews else [],
        })

    out = {
        "meta": {
            "source": "餐厅/坐标：OpenStreetMap Nominatim（ODbL）；画像：14 万条评论 ABSA；停车场为演示数据",
            "count": len(restaurants),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "note": "示例评论来自公开数据集，非该店真实评论；停车场为按坐标偏移生成",
        },
        "restaurants": restaurants,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {len(restaurants)} 家真实 POI 餐厅 -> {OUT}")
    for r in restaurants[:6]:
        print(f"  {r['name']} | {r['cuisine']} | {r['lat']:.5f},{r['lng']:.5f}")


if __name__ == "__main__":
    main()
