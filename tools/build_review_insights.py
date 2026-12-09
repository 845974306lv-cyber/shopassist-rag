# -*- coding: utf-8 -*-
"""离线批量推理：把 14 万条评论里的一部分跑一遍 ABSA 模型，产出「评价洞察」JSON。

产物：data/review_insights.json
    - meta：样本量、模型、生成时间
    - overall：整体正/负/中性/未提及占比
    - aspects：20 个方面的正负分布与正向率
    - top_negative：负向率最高的方面
    - samples：几条典型负向评论（前端展示用）

为什么要离线跑：
    BERT 推理需要 torch + 390MB 权重，在线接口不该背这个包袱；
    离线算好聚合结果，线上只读 JSON，毫秒级返回。
"""
from __future__ import annotations

import csv
import importlib.util
import json
import random
import sys
from datetime import datetime
from pathlib import Path

import torch
from torch.nn.functional import softmax
from transformers import BertTokenizer

ROOT = Path(__file__).resolve().parent.parent
ABSA_ROOT = Path(r"D:\pycharm\ABSA_Project")
DATA_CSV = Path(r"C:\Users\86132\Documents\deepseek-harness\default-workspace")
ab = None
for base in [Path(r"C:\Users\86132\Documents\deepseek-harness\default-workspace")]:
    cand = base / "ai_challenger_asap_140k" / "data" / "test.csv"
    if cand.exists():
        DATA_CSV = cand
        break

OUT = ROOT / "data" / "review_insights.json"
SAMPLE = 800
SEED = 42

sys.path.insert(0, str(ABSA_ROOT))
from config import ASPECTS, ASPECT_CN, ID2LABEL, Config  # noqa: E402

CONF = Config()


def load_model_class():
    spec = importlib.util.spec_from_file_location(
        "absa_model", str(ABSA_ROOT / "04-bert" / "a2_bert_classifer_model.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.BertMultiAspect


def main() -> None:
    if not DATA_CSV.exists():
        raise SystemExit(f"找不到数据文件：{DATA_CSV}")

    # 1. 读数据（只取 text 列）
    rows = []
    with DATA_CSV.open(encoding="utf-8", errors="ignore") as f:
        reader = csv.DictReader(f)
        for r in reader:
            text = (r.get("text") or "").strip()
            if 5 <= len(text) <= 512:
                rows.append(text)
    random.seed(SEED)
    random.shuffle(rows)
    texts = rows[:SAMPLE]
    print(f"样本量: {len(texts)} / 可用 {len(rows)}")

    # 2. 加载模型
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("device:", device)
    BertMultiAspect = load_model_class()
    model = BertMultiAspect().to(device)
    ckpt = ABSA_ROOT / "04-bert" / "save_models" / "best.pt"
    state = torch.load(str(ckpt), map_location="cpu")
    # best.pt 的结构是 {"model": state_dict, "aspects": [...]}
    if isinstance(state, dict) and "model" in state:
        state = state["model"]
    elif isinstance(state, dict) and "state_dict" in state:
        state = state["state_dict"]
    state = {k.replace("module.", ""): v for k, v in state.items()}
    missing, unexpected = model.load_state_dict(state, strict=False)
    if missing or unexpected:
        raise SystemExit(f"权重与模型不匹配：missing={missing[:3]} unexpected={unexpected[:3]}")
    model.eval()

    tokenizer = BertTokenizer.from_pretrained(CONF.bert_path)

    # 3. 批量推理
    counts = {i: {"pos": 0, "neg": 0, "neu": 0, "na": 0} for i in range(len(ASPECTS))}
    samples = []
    batch_size = 32
    max_len = 128

    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        enc = tokenizer(batch, truncation=True, max_length=max_len,
                        padding=True, return_tensors="pt").to(device)
        with torch.no_grad():
            logits = model(enc["input_ids"], enc["attention_mask"]).view(len(batch), len(ASPECTS), 4)
            preds = logits.argmax(dim=-1).cpu().numpy()

        for bi, text in enumerate(batch):
            neg_aspects = []
            for ai in range(len(ASPECTS)):
                label = ID2LABEL[int(preds[bi][ai])]     # -2/-1/0/1
                key = {1: "pos", -1: "neg", 0: "neu"}.get(label, "na")
                counts[ai][key] += 1
                if label == -1:
                    neg_aspects.append(ASPECT_CN[ai])
            if neg_aspects and len(samples) < 5:
                samples.append({"text": text[:80], "negative_aspects": neg_aspects})

        done = min(start + batch_size, len(texts))
        if done % 160 == 0 or done == len(texts):
            print(f"  进度 {done}/{len(texts)}")

    # 4. 聚合
    aspects = []
    total = len(texts)
    overall = {"pos": 0, "neg": 0, "neu": 0, "na": 0}
    for ai, name in enumerate(ASPECTS):
        c = counts[ai]
        mentioned = c["pos"] + c["neg"] + c["neu"]
        aspects.append({
            "name": name,
            "name_cn": ASPECT_CN[ai],
            "pos": c["pos"], "neg": c["neg"], "neu": c["neu"], "na": c["na"],
            "mentioned": mentioned,
            "positive_rate": round(c["pos"] / mentioned, 3) if mentioned else 0.0,
            "negative_rate": round(c["neg"] / mentioned, 3) if mentioned else 0.0,
        })
        for k in overall:
            overall[k] += c[k]

    top_negative = sorted(
        [a for a in aspects if a["mentioned"] >= 20],
        key=lambda x: x["negative_rate"], reverse=True,
    )[:5]

    result = {
        "meta": {
            "source": "AI Challenger 2018 餐饮评论（与 ASAP 合并去重后 140,493 条）",
            "sample": total,
            "model": "bert-base-chinese + 20×4 分类头（best.pt）",
            "device": str(device),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        },
        "overall": {**overall, "reviews": total,
                    "positive_rate": round(overall["pos"] / max(sum(overall.values()), 1), 3)},
        "aspects": aspects,
        "top_negative": top_negative,
        "samples": samples,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已写入", OUT)
    print("负向率 Top5:", [(a["name_cn"], a["negative_rate"]) for a in top_negative])


if __name__ == "__main__":
    main()
