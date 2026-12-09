# -*- coding: utf-8 -*-
"""用 OpenStreetMap Nominatim 把真实餐厅名解析成经纬度（data/geocoded.json）。

用法：
    python tools/geocode_restaurants.py

注意：Nominatim 要求 1 秒 1 次，请勿高频调用；结果仅作学习演示。
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "geocoded.json"
UA = "ShopAssistDemo/1.0 (learning project; contact: none)"

# 杭州西湖/湖滨一带的真实餐厅（名称按公开信息）
NAMES = [
    "楼外楼 杭州 孤山路",
    "外婆家 湖滨 杭州",
    "绿茶餐厅 龙井路 杭州",
    "新白鹿餐厅 解百 杭州",
    "弄堂里 南山路 杭州",
    "桂语山房 杭州",
    "金沙厅 四季酒店 杭州",
    "川味观 延安路 杭州",
    "海底捞 湖滨银泰 杭州",
    "小龙坎 湖滨 杭州",
    "一风堂 嘉里中心 杭州",
    "星巴克 湖滨步行街 杭州",
    "喜茶 湖滨银泰 杭州",
    "蔡澜港式点心 杭州",
    "点都德 湖滨 杭州",
    "西贝莜面村 杭州 延安路",
    "肯德基 湖滨 杭州",
    "胖哥俩肉蟹煲 杭州",
    "和府捞面 杭州 湖滨",
    "奎元馆 解放路 杭州",
]


def geocode(name: str) -> dict | None:
    url = ("https://nominatim.openstreetmap.org/search?format=json&limit=1&q="
           + urllib.parse.quote(name))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    proxy = urllib.request.ProxyHandler({"http": "http://127.0.0.1:12450",
                                         "https": "http://127.0.0.1:12450"})
    opener = urllib.request.build_opener(proxy)
    with opener.open(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data:
        return None
    top = data[0]
    lat, lon = float(top["lat"]), float(top["lon"])
    # 必须落在杭州西湖周边，否则视为误匹配
    if not (30.20 <= lat <= 30.30 and 120.10 <= lon <= 120.22):
        return None
    return {"query": name, "name": top.get("display_name", "").split(",")[0],
            "lat": lat, "lng": lon,
            "display_name": top.get("display_name", "")}


def main() -> None:
    result = {}
    for name in NAMES:
        try:
            item = geocode(name)
            if item:
                result[name] = item
                print(f"OK  {name} -> {item['lat']:.5f},{item['lng']:.5f}  {item['name']}")
            else:
                print(f"MISS {name}")
        except Exception as e:                        # noqa: BLE001
            print(f"ERR {name}: {e}")
        time.sleep(1.2)                               # Nominatim 限速

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入 {len(result)}/{len(NAMES)} 条 -> {OUT}")


if __name__ == "__main__":
    main()
