# -*- coding: utf-8 -*-
"""从 Wikimedia Commons 下载公开授权的商品图 / 菜品图（本地化，避免运行时依赖外网）。

产物：
    static/img/items/<slug>.jpg     订单商品图
    static/img/dishes/<slug>.jpg    菜品图
    data/images.json                名称 → 图片路径映射
    docs/IMAGE_SOURCES.md           图片来源与授权说明

用法：
    python tools/fetch_images.py
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "static" / "img"
OUT = ROOT / "data" / "images.json"
DOC = ROOT / "docs" / "IMAGE_SOURCES.md"
UA = "ShopAssistDemo/1.0 (learning project)"

# 订单商品：显示名 → 英文搜索词 → slug
ITEMS = [
    ("无线蓝牙耳机 Pro 降噪版", "wireless earbuds", "earbuds"),
    ("跑步鞋 缓震透气", "running shoes", "running-shoes"),
    ("人体工学椅 护腰款", "office chair", "office-chair"),
    ("纯棉四件套 1.8m 床", "bedding set", "bedding"),
    ("氨基酸洁面乳 120g", "face cleanser", "cleanser"),
    ("云南高山蓝莓 125g*4 盒", "blueberries", "blueberries"),
    ("机械键盘 87 键", "mechanical keyboard", "keyboard"),
    ("小米保温杯 500ml", "thermos bottle", "thermos"),
    ("蓝牙音箱 便携款", "bluetooth speaker", "speaker"),
    ("空气炸锅 5L", "air fryer", "air-fryer"),
    ("成猫粮 5kg", "cat food", "cat-food"),
    ("洗衣液 3kg 补充装", "laundry detergent", "detergent"),
]

# 菜品：中文名 → 英文/中文搜索词 → slug
DISHES = [
    ("东坡肉", "Dongpo pork", "dongpo-pork"),
    ("龙井虾仁", "Longjing shrimp", "longjing-shrimp"),
    ("西湖醋鱼", "West Lake fish", "west-lake-fish"),
    ("叫花鸡", "beggars chicken", "beggars-chicken"),
    ("牛油锅底", "hot pot", "hotpot"),
    ("毛肚", "beef tripe", "tripe"),
    ("鸭肠", "duck intestine", "duck-intestine"),
    ("虾滑", "shrimp paste", "shrimp-paste"),
    ("豚骨拉面", "tonkotsu ramen", "ramen"),
    ("三文鱼刺身", "salmon sashimi", "sashimi"),
    ("寿司拼盘", "sushi platter", "sushi"),
    ("虾饺皇", "har gow", "hargow"),
    ("烧鹅", "roast goose", "roast-goose"),
    ("流沙包", "custard bun", "custard-bun"),
    ("拿铁", "latte", "latte"),
    ("美式", "americano coffee", "americano"),
    ("可颂", "croissant", "croissant"),
    ("幽兰拿铁", "milk tea", "milk-tea"),
    ("芝士葡萄", "grape tea", "grape-tea"),
    ("多肉葡萄", "grape drink", "grape-drink"),
    ("虾爆鳝面", "eel noodles", "eel-noodles"),
    ("片儿川", "noodles soup", "noodles"),
    ("腰花面", "pork noodles", "pork-noodles"),
    ("大盘鸡", "big plate chicken", "big-plate-chicken"),
    ("羊肉串", "lamb skewer", "lamb-skewer"),
    ("莜面", "oat noodles", "oat-noodles"),
    ("香辣鸡腿堡", "chicken burger", "chicken-burger"),
    ("薯条", "french fries", "fries"),
    ("可乐", "cola drink", "cola"),
    ("肉蟹煲", "crab pot", "crab-pot"),
    ("明虾", "prawns", "prawns"),
    ("花蛤", "clams", "clams"),
    ("龙井茶香鸡", "roast chicken", "tea-chicken"),
    ("桂花糖藕", "lotus root", "lotus-root"),
    ("宋嫂鱼羹", "fish soup", "fish-soup"),
    ("葱包桧", "scallion pancake", "scallion-pancake"),
    ("定胜糕", "rice cake", "rice-cake"),
    ("招牌炒饭", "fried rice", "fried-rice"),
    ("时令蔬菜", "stir fried vegetables", "vegetables"),
    ("例汤", "soup bowl", "soup"),
    ("玛格丽特披萨", "margherita pizza", "pizza"),
    ("奶油培根意面", "carbonara pasta", "pasta"),
    ("牛排", "steak", "steak"),
    ("冬阴功汤", "tom yum soup", "tom-yum"),
    ("越南河粉", "pho", "pho"),
    ("泰式炒河粉", "pad thai", "pad-thai"),
    ("烤茄子", "grilled eggplant", "eggplant"),
    ("烤生蚝", "grilled oysters", "oysters"),
]


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    # Commons 在部分网络下直连会挂起：优先走本地代理，失败再直连
    proxy = urllib.request.ProxyHandler({"http": "http://127.0.0.1:12450",
                                         "https": "http://127.0.0.1:12450"})
    try:
        return urllib.request.build_opener(proxy).open(req, timeout=20)
    except Exception:
        return urllib.request.build_opener().open(req, timeout=20)


def wiki_thumb(query: str, name: str) -> dict | None:
    """Commons 搜索失败时的备用图源：维基百科条目缩略图（同样来自 Commons）。"""
    for lang, term in (("en", query), ("zh", name)):
        try:
            url = (f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/"
                   + urllib.parse.quote(term))
            with _open(url) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            thumb = (data.get("thumbnail") or {}).get("source")
            if thumb and data.get("type") == "standard":
                return {"title": data.get("title", term), "thumb": thumb,
                        "page": (data.get("content_urls", {}).get("desktop", {}) or {}).get("page", ""),
                        "license": "Wikipedia (CC BY-SA)", "artist": ""}
        except Exception:
            continue
    return None


def fetch_by_title(title: str) -> dict | None:
    """按 Commons 文件名精确取图（人工挑选后的 override）。"""
    params = {
        "action": "query", "titles": title, "prop": "imageinfo",
        "iiprop": "url|extmetadata", "iiurlwidth": 480, "format": "json",
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    with _open(url) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for page in ((data.get("query") or {}).get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        if not info.get("thumburl"):
            continue
        meta = info.get("extmetadata") or {}
        return {"title": page.get("title", title), "thumb": info["thumburl"],
                "page": info.get("descriptionurl", ""),
                "license": (meta.get("LicenseShortName") or {}).get("value", ""),
                "artist": (meta.get("Artist") or {}).get("value", "")}
    return None


def search(query: str) -> dict | None:
    params = {
        "action": "query", "generator": "search", "gsrsearch": query,
        "gsrnamespace": 6, "gsrlimit": 3, "prop": "imageinfo",
        "iiprop": "url|extmetadata", "iiurlwidth": 480, "format": "json",
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    with _open(url) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    pages = (data.get("query") or {}).get("pages") or {}
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        thumb = info.get("thumburl")
        if not thumb:
            continue
        meta = info.get("extmetadata") or {}
        return {
            "title": page.get("title", ""),
            "thumb": thumb,
            "page": info.get("descriptionurl", ""),
            "license": (meta.get("LicenseShortName") or {}).get("value", ""),
            "artist": (meta.get("Artist") or {}).get("value", ""),
        }
    return None


def main() -> None:
    from concurrent.futures import ThreadPoolExecutor
    import os
    workers = int(os.getenv('IMG_WORKERS', '3'))

    for sub in ("items", "dishes"):
        (IMG / sub).mkdir(parents=True, exist_ok=True)

    result = {"items": {}, "dishes": {}, "sources": []}
    old_src = {}
    if OUT.exists():
        try:
            old_src = {s["name"]: s for s in json.loads(OUT.read_text(encoding="utf-8")).get("sources", [])}
        except Exception:
            old_src = {}

    ov_path = ROOT / "data" / "image_overrides.json"
    overrides = json.loads(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
    tasks = []
    for kind, rows in (("items", ITEMS), ("dishes", DISHES)):
        for name, query, slug in rows:
            tasks.append((kind, name, query, slug))

    def work(task):
        kind, name, query, slug = task
        path = IMG / kind / f"{slug}.jpg"
        rel = f"/static/img/{kind}/{slug}.jpg"
        try:
            rel = f"/static/img/{kind}/{slug}.jpg"
            override = overrides.get(name) if kind == "dishes" else None
            if override:
                hit = fetch_by_title(override)
                if hit and hit["thumb"]:
                    with _open(hit["thumb"]) as resp:
                        path.write_bytes(resp.read())
                    print(f"OVR {name} -> {override}")
                    return kind, name, rel, {"name": name, "file": hit["title"], "page": hit["page"],
                                             "license": hit["license"], "artist": hit["artist"],
                                             "local": rel}
            if path.exists() and path.stat().st_size > 2000:
                src = old_src.get(name) or {"name": name, "file": "(cached)", "page": "",
                                            "license": "", "artist": "", "local": rel}
                src["local"] = rel
                return kind, name, rel, src
            time.sleep(2.0 if workers == 1 else 0.4)   # 避免 429
            hit = search(query) or wiki_thumb(query, name)
            if not hit:
                print(f"MISS {name} ({query})")
                return None
            with _open(hit["thumb"]) as resp:
                path.write_bytes(resp.read())
            print(f"OK  {name} -> {slug}.jpg")
            return kind, name, rel, {"name": name, "file": hit["title"], "page": hit["page"],
                                     "license": hit["license"], "artist": hit["artist"],
                                     "local": rel}
        except Exception as e:                     # noqa: BLE001
            print(f"ERR {name}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(work, tasks):
            if not res:
                continue
            kind, name, rel, src = res
            result[kind][name] = rel
            result["sources"].append(src)

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 图片来源与授权", "",
             "图片均来自 [Wikimedia Commons](https://commons.wikimedia.org)，按各自页面标注的许可使用；",
             "仅用于学习演示，商业使用请逐一核对许可条款。", "",
             "| 名称 | Commons 文件 | 许可 | 作者 |", "|---|---|---|---|"]
    for s in result["sources"]:
        lines.append(f"| {s['name']} | [{s['file']}]({s['page']}) | {s['license']} | {s['artist']} |")
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n完成：商品 {len(result['items'])} 张，菜品 {len(result['dishes'])} 张")
    print(f"映射：{OUT}\n授权：{DOC}")


if __name__ == "__main__":
    main()
