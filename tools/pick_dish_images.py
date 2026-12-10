# -*- coding: utf-8 -*-
"""为 10 道高频菜抓候选图，拼成对比图，人工挑选后写入 data/image_overrides.json。"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "_pick"
SHEET = ROOT / "docs" / "screenshots" / "dish_candidates.png"
UA = "ShopAssistDemo/1.0 (learning project)"

DISHES = [
    ("东坡肉", "Dongpo pork", "dongpo-pork"),
    ("龙井虾仁", "Longjing shrimp", "longjing-shrimp"),
    ("西湖醋鱼", "West Lake fish", "west-lake-fish"),
    ("火锅", "hot pot", "hotpot"),
    ("拿铁", "latte", "latte"),
    ("虾饺", "har gow", "hargow"),
    ("拉面", "ramen", "ramen"),
    ("寿司", "sushi platter", "sushi"),
    ("披萨", "margherita pizza", "pizza"),
    ("牛排", "steak", "steak"),
]


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    proxy = urllib.request.ProxyHandler({"http": "http://127.0.0.1:12450",
                                         "https": "http://127.0.0.1:12450"})
    try:
        return urllib.request.build_opener(proxy).open(req, timeout=20)
    except Exception:
        return urllib.request.build_opener().open(req, timeout=20)


def search(query: str, limit: int = 6) -> list[dict]:
    params = {
        "action": "query", "generator": "search", "gsrsearch": query,
        "gsrnamespace": 6, "gsrlimit": limit, "prop": "imageinfo",
        "iiprop": "url|extmetadata", "iiurlwidth": 320, "format": "json",
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    with _open(url) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    rows = []
    for page in ((data.get("query") or {}).get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        if not info.get("thumburl"):
            continue
        meta = info.get("extmetadata") or {}
        rows.append({
            "title": page.get("title", ""),
            "thumb": info["thumburl"],
            "page": info.get("descriptionurl", ""),
            "license": (meta.get("LicenseShortName") or {}).get("value", ""),
        })
    return rows


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    cand_path = OUT_DIR / "candidates.json"
    sheet_rows = []
    candidates = json.loads(cand_path.read_text(encoding="utf-8")) if cand_path.exists() else {}

    if not candidates:
        for name, query, slug in DISHES:
            try:
                rows = search(query)
            except Exception as e:                       # noqa: BLE001
                print(f"ERR {name}: {e}")
                rows = []
            candidates[name] = rows
            d = OUT_DIR / slug
            d.mkdir(parents=True, exist_ok=True)
            for i, r in enumerate(rows):
                path = d / f"{i}.jpg"
                if not path.exists():
                    try:
                        with _open(r["thumb"]) as resp:
                            path.write_bytes(resp.read())
                    except Exception as e:               # noqa: BLE001
                        print(f"  ERR download {name} #{i}: {e}")
            print(f"{name}: {len(rows)} 张候选")
            time.sleep(1.0)
        cand_path.write_text(json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8")

    for name, query, slug in DISHES:
        d = OUT_DIR / slug
        thumbs = sorted(d.glob("*.jpg"), key=lambda p: int(p.stem))
        sheet_rows.append((name, thumbs))

    # 拼图：每行一道菜，最多 6 列
    TW, TH, PAD, LABEL = 200, 150, 6, 26
    cols = 6
    rows_n = len(sheet_rows)
    W = cols * (TW + PAD) + PAD
    H = rows_n * (TH + LABEL + PAD) + PAD
    sheet = Image.new("RGB", (W, H), (250, 251, 252))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
        small = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 13)
    except Exception:
        font = small = None

    for ri, (name, paths) in enumerate(sheet_rows):
        y = PAD + ri * (TH + LABEL + PAD)
        draw.text((PAD, y), f"{name}", fill=(20, 20, 20), font=font)
        for ci, p in enumerate(paths[:cols]):
            x = PAD + ci * (TW + PAD)
            try:
                im = Image.open(p).convert("RGB")
                im.thumbnail((TW, TH))
                sheet.paste(im, (x, y + LABEL))
            except Exception:
                pass
            draw.text((x + 4, y + LABEL + TH - 16), f"#{ci}", fill=(255, 80, 0), font=small)

    SHEET.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(SHEET, quality=88)
    print("拼图:", SHEET)


if __name__ == "__main__":
    main()
