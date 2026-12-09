# -*- coding: utf-8 -*-
"""重排：bge-reranker-large 对 (query, 文档) 逐对打分。

为什么需要：
- 向量检索是"双塔"，query 和 doc 分开编码后再算相似度，快但粗；
- reranker 是"交叉编码"，把 query 和 doc 拼在一起送进模型，准但慢；
- 所以只对召回的 topK（20 条左右）精排，不全量跑。
"""
from __future__ import annotations

from typing import List, Sequence, Tuple

from base import Config, logger


class Reranker:
    def __init__(self, model_path: str | None = None, use_fp16: bool = True) -> None:
        self.conf = Config()
        self.model_path = model_path or self.conf.RERANKER_PATH
        self.use_fp16 = use_fp16
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from FlagEmbedding import FlagReranker

            logger.info(f"加载 reranker: {self.model_path}")
            self._model = FlagReranker(self.model_path, use_fp16=self.use_fp16)
            logger.info("reranker 加载完成")
        return self._model

    def score(self, query: str, docs: Sequence[str]) -> List[float]:
        """返回每条文档与 query 的相关性分数（已归一化到 0~1）。"""
        if not docs:
            return []
        pairs = [[query, d] for d in docs]
        scores = self.model.compute_score(pairs, normalize=True)
        # compute_score 单条时返回 float，这里统一成 list
        if isinstance(scores, (int, float)):
            return [float(scores)]
        return [float(s) for s in scores]

    def rerank(self, query: str, hits: List[dict], top_k: int) -> List[dict]:
        """对检索结果重排，返回前 top_k 条，并写回 rerank_score。"""
        if not hits:
            return []
        scores = self.score(query, [h["text"] for h in hits])
        for h, s in zip(hits, scores):
            h["rerank_score"] = s
        ranked = sorted(hits, key=lambda x: x.get("rerank_score", 0.0), reverse=True)
        return ranked[:top_k]
