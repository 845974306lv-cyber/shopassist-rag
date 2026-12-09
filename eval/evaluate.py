# -*- coding: utf-8 -*-
"""检索质量评估：Hit@5 + MRR，三种配置对比。

只跑检索、不调用 LLM，所以：
- 快（几秒到几十秒）；
- 可重复；
- 不花钱。

用法：
    python -m eval.evaluate
    python -m eval.evaluate --k 5 --modes dense hybrid hybrid_rerank
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List

from base import logger
from retrieval.pipeline import RetrievalPipeline

TESTSET = Path(__file__).resolve().parent / "testset.jsonl"


def load_testset(path: Path | None = None) -> List[Dict]:
    items = []
    with (path or TESTSET).open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def doc_stem(source: str) -> str:
    return os.path.splitext(source or "")[0]


def evaluate_mode(pipeline: RetrievalPipeline, items: List[Dict], mode: str, k: int) -> Dict:
    hit = 0
    hit1 = 0
    rr = 0.0
    misses = []
    for item in items:
        hits = pipeline.retrieve(item["question"], top_k=k, mode=mode)
        rank = None
        for i, h in enumerate(hits, 1):
            if doc_stem(h.get("source", "")) == item["expected_doc"]:
                rank = i
                break
        if rank:
            hit += 1
            if rank == 1:
                hit1 += 1
            rr += 1.0 / rank
        else:
            misses.append(item["question"])
    n = max(len(items), 1)
    return {
        "mode": mode,
        "hit@k": hit / n,
        "hit@1": hit1 / n,
        "mrr": rr / n,
        "hits": hit,
        "total": len(items),
        "misses": misses,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--modes", nargs="+", default=["dense", "hybrid", "hybrid_rerank"])
    parser.add_argument("--testset", default=None, help="测试集路径，默认 eval/testset.jsonl")
    args = parser.parse_args()

    testset_path = Path(args.testset) if args.testset else TESTSET
    items = load_testset(testset_path)
    logger.info(f"测试集 {testset_path.name}，{len(items)} 条，评估 top-{args.k}")

    pipeline = RetrievalPipeline()
    rows = []
    for mode in args.modes:
        r = evaluate_mode(pipeline, items, mode, args.k)
        rows.append(r)
        logger.info(f"{mode:15s} Hit@1={r['hit@1']:.3f}  Hit@{args.k}={r['hit@k']:.3f}  MRR={r['mrr']:.3f}")

    print("\n| 配置 | Hit@1 | Hit@%d | MRR | 命中/总数 |" % args.k)
    print("|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['mode']} | {r['hit@1']:.3f} | {r['hit@k']:.3f} | {r['mrr']:.3f} | {r['hits']}/{r['total']} |")

    for r in rows:
        if r["misses"]:
            print(f"\n[{r['mode']}] 未命中 {len(r['misses'])} 条：")
            for q in r["misses"]:
                print("  -", q)


if __name__ == "__main__":
    main()
