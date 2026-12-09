# -*- coding: utf-8 -*-
"""从 OpenStreetMap Nominatim 抓取西湖东侧的真实餐饮 POI（data/osm_pois.json）。

说明：
- 只用公开的 Nominatim 搜索接口，1.3 秒/次，遵守其使用政策；
- 结果仅用于学习演示，坐标来自 OSM（ODbL）；
- 名称可能是中文或英文，按关键词归类菜系。
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "osm_pois.json"
UA = "ShopAssistDemo/1.0 (learning project; contact: none)"
# 西湖东侧/湖滨商圈（避开湖面）
VIEWBOX = "120.145,30.272,120.195,30.235"

QUERIES = [
    ("restaurant", "综合"),
    ("餐厅", "综合"),
    ("cafe", "咖啡"),
    ("咖啡", "咖啡"),
    ("火锅", "火锅"),
    ("hotpot", "火锅"),
    ("面馆", "面食"),
    ("noodle", "面食"),
    ("小吃", "小吃"),
    ("fast_food", "快餐"),
    ("茶饮", "茶饮"),
    ("日料", "日料"),
    ("火锅店", "火锅"),
]


def fetch(q: str) -> list[dict]:
    url = ("https://nominatim.openstreetmap.org/search?format=json&limit=20&bounded=1"
           f"&viewbox={VIEWBOX}&q=" + urllib.parse.quote(q))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    proxy = urllib.request.ProxyHandler({"http": "http://127.0.0.1:12450",
                                         "https": "http://127.0.0.1:12450"})
    with urllib.request.build_opener(proxy).open(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    seen: dict[str, dict] = {}
    for q, cuisine in QUERIES:
        try:
            rows = fetch(q)
        except Exception as e:                        # noqa: BLE001
            print(f"ERR {q}: {e}")
            continue
        print(f"{q}: {len(rows)} 条")
        for r in rows:
            name = (r.get("name") or "").strip()
            if not name or len(name) < 2:
                continue
            try:
                lat, lng = float(r["lat"]), float(r["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            key = f"{name}@{round(lat, 4)},{round(lng, 4)}"
            if key in seen:
                continue
            seen[key] = {
                "name": name,
                "lat": lat,
                "lng": lng,
                "cuisine": cuisine,
                "address": (r.get("display_name") or "").split(",")[0],
                "osm_type": r.get("type", ""),
            }
        time.sleep(1.3)

    items = list(seen.values())
    OUT.write_text(json.dumps({"source": "OpenStreetMap Nominatim (ODbL)",
                               "viewbox": VIEWBOX, "count": len(items),
                               "items": items}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n去重后 {len(items)} 家 -> {OUT}")
    for it in items[:8]:
        print(" ", it["name"], it["cuisine"], round(it["lat"], 5), round(it["lng"], 5))


if __name__ == "__main__":
    main()
