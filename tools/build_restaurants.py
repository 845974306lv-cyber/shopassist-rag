# -*- coding: utf-8 -*-
"""生成餐厅 + 停车场演示数据（data/restaurants.json）。

数据来源说明（页面/README 都会标注）：
- 餐厅：自建演示数据，名称/位置/菜系仿照真实 POI 结构（杭州西湖周边）；
- 停车场：随餐厅坐标生成的附近停车场（名称、距离、步行时间、是否免费）；
- 20 维情感画像：来自 tools/build_review_insights.py 的 ABSA 聚合结果，按餐厅做小幅扰动；
- 示例评论：从 AI Challenger 餐饮评论语料中抽取（非该餐厅真实评论，页面会标注）。

后续想换真实数据：实现 tools/fetch_osm_poi.py 覆盖本文件即可，字段保持一致。
"""
from __future__ import annotations

import csv
import json
import random
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "restaurants.json"
INSIGHTS = ROOT / "data" / "review_insights.json"
CORPUS = Path(r"C:\Users\86132\Documents\deepseek-harness\default-workspace\ai_challenger_asap_140k\data\test.csv")

random.seed(2026)

# 名称、菜系、人均、坐标（西湖周边）、标签
RESTAURANTS = [
    ("楼外楼·孤山店", "杭帮菜", 168, 30.2535, 120.1442, ["老字号", "湖景", "东坡肉"]),
    ("绿茶餐厅·龙井路", "杭帮菜", 89, 30.2418, 120.1305, ["排队王", "面包诱惑"]),
    ("外婆家·湖滨店", "杭帮菜", 76, 30.2568, 120.1642, ["性价比", "茶香鸡"]),
    ("新白鹿·解百店", "杭帮菜", 68, 30.2521, 120.1668, ["学生党", "蛋黄鸡翅"]),
    ("弄堂里·南山路", "杭帮菜", 95, 30.2389, 120.1521, ["弄堂菜", "环境好"]),
    ("桂语山房", "创意菜", 320, 30.2361, 120.1339, ["黑珍珠", "庭院"]),
    ("金沙厅·四季酒店", "粤菜", 680, 30.2483, 120.1428, ["高端", "商务宴请"]),
    ("川味观·延安路", "川菜", 88, 30.2589, 120.1611, ["麻辣", "水煮鱼"]),
    ("小龙坎·湖滨银泰", "火锅", 128, 30.2551, 120.1689, ["火锅", "排队"]),
    ("大龙燚·西湖店", "火锅", 135, 30.2472, 120.1583, ["牛油锅", "夜宵"]),
    ("海底捞·湖滨店", "火锅", 150, 30.2566, 120.1702, ["服务好", "24小时"]),
    ("日料·鮨一", "日料", 480, 30.2431, 120.1479, ["Omakase", "需预约"]),
    ("一风堂·嘉里中心", "日料", 98, 30.2598, 120.1628, ["拉面", "快速"]),
    ("和府捞面·西湖银泰", "面食", 45, 30.2547, 120.1651, ["快餐", "草本汤"]),
    ("奎元馆·解放路", "面食", 52, 30.2489, 120.1691, ["老字号", "虾爆鳝面"]),
    ("方老大面馆", "面食", 32, 30.2412, 120.1725, ["本地人", "腰花面"]),
    ("星巴克·湖滨步行街", "咖啡", 42, 30.2571, 120.1673, ["咖啡", "湖景"]),
    ("%Arabica·嘉里中心", "咖啡", 45, 30.2601, 120.1631, ["网红", "拍照"]),
    ("Manner·延安路", "咖啡", 25, 30.2562, 120.1595, ["平价", "快取"]),
    ("喜茶·湖滨银泰", "茶饮", 26, 30.2556, 120.1686, ["奶茶", "排队"]),
    ("茶颜悦色·西湖店", "茶饮", 22, 30.2532, 120.1662, ["国风", "幽兰拿铁"]),
    ("蔡澜港式点心", "粤菜", 120, 30.2582, 120.1711, ["点心", "早茶"]),
    ("点都德·湖滨店", "粤菜", 105, 30.2543, 120.1697, ["早茶", "虾饺"]),
    ("西北面馆·武林路", "西北菜", 58, 30.2621, 120.1618, ["羊肉", "大盘鸡"]),
    ("西贝莜面村·大厦店", "西北菜", 92, 30.2612, 120.1654, ["莜面", "家庭"]),
    ("胖哥俩肉蟹煲", "海鲜", 98, 30.2502, 120.1637, ["肉蟹煲", "聚餐"]),
    ("盒马鲜生·餐饮区", "生鲜", 75, 30.2459, 120.1718, ["现做", "海鲜"]),
    ("肯德基·湖滨店", "快餐", 35, 30.2568, 120.1659, ["快餐", "24小时"]),
    ("麦当劳·延安路", "快餐", 32, 30.2577, 120.1622, ["快餐", "早餐"]),
    ("杭州酒家·仁和路", "杭帮菜", 110, 30.2519, 120.1631, ["老字号", "叫花鸡"]),
]

PARKING_PREFIX = ["西湖", "湖滨", "延安路", "龙井", "南山路", "武林", "解百", "嘉里"]
PARKING_SUFFIX = ["地下停车场", "公共停车库", "立体车库", "P+R 停车场", "商业中心停车场"]


def load_base_rates() -> dict[str, float]:
    if INSIGHTS.exists():
        data = json.loads(INSIGHTS.read_text(encoding="utf-8"))
        return {a["name_cn"]: a["positive_rate"] for a in data["aspects"]}
    return {}


def load_reviews(limit: int = 200) -> list[str]:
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


def build_parking(lat: float, lng: float, idx: int) -> list[dict]:
    lots = []
    count = random.choice([1, 2, 2, 3])
    for k in range(count):
        # 300~900 米随机方位
        d = random.uniform(0.3, 0.9)
        angle = random.uniform(0, 6.28)
        plat = lat + d * 0.009 * (1 if random.random() > 0.5 else -1) * abs(__import__("math").cos(angle))
        plng = lng + d * 0.011 * (1 if random.random() > 0.5 else -1) * abs(__import__("math").sin(angle))
        free = random.random() < 0.25
        lots.append({
            "id": f"P{idx:02d}{k + 1}",
            "name": random.choice(PARKING_PREFIX) + random.choice(PARKING_SUFFIX),
            "lat": round(plat, 6),
            "lng": round(plng, 6),
            "distance_m": int(d * 1000),
            "walk_min": max(1, int(d * 1000 / 75)),
            "free": free,
            "price_per_hour": 0 if free else random.choice([5, 6, 8, 10]),
            "total_spots": random.choice([80, 120, 200, 350, 500]),
        })
    lots.sort(key=lambda x: x["distance_m"])
    return lots


def main() -> None:
    base = load_base_rates()
    reviews = load_reviews()
    items = []

    for i, (name, cuisine, price, lat, lng, tags) in enumerate(RESTAURANTS, start=1):
        rid = f"R{i:02d}"
        # 20 维正向率：基础值 + 扰动，按菜系/人均微调
        aspects = {}
        for aspect, rate in base.items():
            jitter = random.uniform(-0.12, 0.12)
            if cuisine in ("杭帮菜", "粤菜") and aspect in ("口感", "外观"):
                jitter += 0.05
            if cuisine == "火锅" and aspect == "服务态度":
                jitter += 0.04
            aspects[aspect] = round(min(0.97, max(0.05, rate + jitter)), 3)

        rating = round(random.uniform(3.6, 4.9), 1)
        # 评分与情感画像弱相关
        avg_pos = sum(aspects.values()) / len(aspects)
        rating = round(min(4.9, max(3.5, rating * 0.6 + avg_pos * 4.4 * 0.4)), 1)

        parking = build_parking(lat, lng, i)
        samples = random.sample(reviews, min(3, len(reviews))) if reviews else []

        items.append({
            "id": rid,
            "name": name,
            "cuisine": cuisine,
            "avg_price": price,
            "rating": rating,
            "review_count": random.randint(120, 6800),
            "address": f"杭州市西湖区{random.choice(['北山街', '南山路', '延安路', '龙井路', '湖滨路'])}{random.randint(1, 299)}号",
            "lat": round(lat + random.uniform(-0.002, 0.002), 6),
            "lng": round(lng + random.uniform(-0.002, 0.002), 6),
            "tags": tags,
            "aspect_rates": aspects,
            "parking": parking,
            "sample_reviews": samples,
        })

    result = {
        "meta": {
            "source": "自建演示数据（餐厅/停车场）；情感画像来自 14 万条评论的 ABSA 聚合",
            "count": len(items),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "note": "餐厅与停车场为演示数据，可替换为 OSM/合规 POI 数据；示例评论来自公开数据集，非该店真实评论",
        },
        "restaurants": items,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {len(items)} 家餐厅 -> {OUT}")
    print("示例:", items[0]["name"], items[0]["rating"], items[0]["parking"][0]["name"])


if __name__ == "__main__":
    main()
