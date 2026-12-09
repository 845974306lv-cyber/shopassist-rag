# -*- coding: utf-8 -*-
"""BGE-M3 编码器：一次编码同时产出稠密向量和稀疏权重。

- 稠密向量：1024 维浮点，表达语义，用于向量检索；
- 稀疏权重：token_id -> 权重，本质是可学习的 BM25，用于关键词召回。

注意：FlagEmbedding 的 lexical_weights 返回的 key 是字符串，入库前必须转 int，
否则 Milvus 会报类型错误。
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from base import Config, logger


class BGEM3Embedder:
    def __init__(self, model_path: str | None = None, use_fp16: bool = True) -> None:
        self.conf = Config()
        self.model_path = model_path or self.conf.BGE_M3_PATH
        self.use_fp16 = use_fp16
        self._model = None

    @property
    def model(self):
        """懒加载：第一次用时才把 2GB 模型读进内存。"""
        if self._model is None:
            from FlagEmbedding import BGEM3FlagModel

            logger.info(f"加载 BGE-M3: {self.model_path}")
            self._model = BGEM3FlagModel(self.model_path, use_fp16=self.use_fp16)
            logger.info("BGE-M3 加载完成")
        return self._model

    def encode(self, texts: List[str]) -> Tuple[List[List[float]], List[Dict[int, float]]]:
        """批量编码，返回 (稠密向量列表, 稀疏权重列表)。"""
        out = self.model.encode(
            texts,
            batch_size=8,
            max_length=8192,
            return_dense=True,
            return_sparse=True,
            return_colbert_vecs=False,
        )
        dense = [v.tolist() for v in out["dense_vecs"]]
        sparse = [
            {int(k): float(v) for k, v in weights.items()}
            for weights in out["lexical_weights"]
        ]
        return dense, sparse

    def encode_query(self, query: str) -> Tuple[List[float], Dict[int, float]]:
        """单条 query 编码，检索时用。"""
        dense, sparse = self.encode([query])
        return dense[0], sparse[0]
