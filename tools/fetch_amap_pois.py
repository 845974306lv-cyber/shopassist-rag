# -*- coding: utf-8 -*-
"""用高德 POI 搜索 API 抓真实店铺（data/amap_pois.json）。

用法：
    1. 去 https://lbs.amap.com 申请免费 Web 服务 Key（个人开发者即可）
    2. 把 Key 写进 config.local.ini：
           [amap]
           key = 你的Key
       或设置环境变量 AMAP_KEY
    3. python tools/fetch_amap_pois.py

产出字段：
    name / address / lat / lng / cuisine / rating / cost / source="amap"

注意：高德 POI 的评分与人均来自 biz_ext，可能为空；评论不在开放数据内。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from base import Config  # noqa: E402

OUT = ROOT / "data" / "amap_pois.json"
CITY = "杭州"
KEYWORDS = ["餐厅", "火锅", "咖啡", "日料", "粤菜", "面馆", "烧烤", "快餐", "茶饮", "西餐", "海鲜"]
MAX_PAGES = 3          # 每个关键词最多 3 页 × 25 条


def get_key() -> str:
    key = os.getenv("AMAP_KEY") or ""
    if not key:
        try:
            key = Config()._get("amap", "key", "")  # noqa: SLF001
        except Exception:
            key = ""
    return (key or "").strip()


def fetch(key: str, keyword: str, page: int) -> list[dict]:
    params = {
        "key": key, "keywords": keyword, "city": CITY, "citylimit": "true",
        "offset": 25, "page": page, "extensions": "all",
    }
    url = "https://restapi.amap.com/v3/place/text?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "ShopAssistDemo/1.0"})
    # 高德是国内接口：先直连，失败再走代理
    try:
        with urllib.request.build_opener().open(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        proxy = urllib.request.ProxyHandler({"http": "http://127.0.0.1:12450",
                                             "https": "http://127.0.0.1:12450"})
        with urllib.request.build_opener(proxy).open(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    if data.get("status") != "1":
        raise RuntimeError(f"高德返回错误：{data.get('info')} ({data.get('infocode')})")
    return data.get("pois", [])


def main() -> None:
    key = get_key()
    if not key or len(key) < 10:
        raise SystemExit(
            "缺少高德 Key。请到 https://lbs.amap.com 申请 Web 服务 Key，\n"
            "写入 config.local.ini 的 [amap] key = xxx，或设置环境变量 AMAP_KEY。"
        )

    seen: dict[str, dict] = {}
    for kw in KEYWORDS:
        for page in range(1, MAX_PAGES + 1):
            try:
                pois = fetch(key, kw, page)
            except Exception as e:                 # noqa: BLE001
                print(f"ERR {kw} p{page}: {e}")
                break
            if not pois:
                break
            for p in pois:
                name = (p.get("name") or "").strip()
                loc = (p.get("location") or "").split(",")
                if not name or len(loc) != 2:
                    continue
                try:
                    lng, lat = float(loc[0]), float(loc[1])
                except ValueError:
                    continue
                biz = p.get("biz_ext") or {}
                rating = float(biz["rating"]) if str(biz.get("rating", "")).replace(".", "").isdigit() else None
                cost = float(biz["cost"]) if str(biz.get("cost", "")).replace(".", "").isdigit() else None
                key2 = f"{name}@{round(lat, 4)},{round(lng, 4)}"
                if key2 in seen:
                    continue
                seen[key2] = {
                    "name": name, "address": p.get("address") or "",
                    "lat": lat, "lng": lng,
                    "cuisine": kw, "rating": rating, "cost": cost,
                    "typecode": p.get("typecode", ""), "source": "amap",
                }
            time.sleep(0.25)

    items = list(seen.values())
    OUT.write_text(json.dumps({"source": "高德 POI 搜索（Web 服务 API）",
                               "city": CITY, "count": len(items),
                               "items": items}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"去重后 {len(items)} 家 -> {OUT}")
    for it in items[:10]:
        print(f"  {it['name']} | {it['cuisine']} | {it['rating']} | ¥{it['cost']}")


if __name__ == "__main__":
    main()
