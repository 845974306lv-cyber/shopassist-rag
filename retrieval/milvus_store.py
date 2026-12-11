# -*- coding: utf-8 -*-
"""Milvus 封装：建表、写入、混合检索。

表结构（collection: chunks）：
- id           主键，自己生成
- dense        稠密向量 1024 维
- sparse       稀疏向量（词表维度，BGE-M3 词表约 25 万）
- text         子块原文
- parent_id    父块 id（去重用）
- parent_text  父块全文（喂 LLM 用）
- doc_title    文档标题
- source       来源文件名

索引：
- dense  → IVF_FLAT / IP / nlist=128
- sparse → SPARSE_INVERTED_INDEX / IP
"""
from __future__ import annotations

from typing import Dict, List, Optional

from base import Config, logger


class MilvusStore:
    def __init__(self) -> None:
        import os

        from pymilvus import MilvusClient

        self.conf = Config()
        self.collection = self.conf.COLLECTION
        uri = (self.conf._get("milvus", "uri", "") or "").strip()   # noqa: SLF001
        if uri and (uri.endswith(".db") or os.path.isabs(uri)):
            # Milvus Lite：本地文件，无需 Docker
            self.client = MilvusClient(uri=os.path.abspath(uri))
            logger.info(f"已连接 Milvus Lite：{os.path.abspath(uri)}")
        else:
            self.client = MilvusClient(
                uri=f"http://{self.conf.MILVUS_HOST}:{self.conf.MILVUS_PORT}",
                db_name=self.conf.MILVUS_DB,
            )
            logger.info(f"已连接 Milvus {self.conf.MILVUS_HOST}:{self.conf.MILVUS_PORT}")

    # ---------------- 建表 ----------------
    def has_collection(self) -> bool:
        return self.client.has_collection(self.collection)

    def drop(self) -> None:
        if self.has_collection():
            self.client.drop_collection(self.collection)
            logger.info(f"已删除集合 {self.collection}")

    def ensure_collection(self) -> None:
        """不存在才建，重复调用无副作用。"""
        from pymilvus import DataType

        if self.has_collection():
            logger.info(f"集合 {self.collection} 已存在，跳过建表")
            return

        schema = self.client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("dense", DataType.FLOAT_VECTOR, dim=1024)
        schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        schema.add_field("text", DataType.VARCHAR, max_length=8192)
        schema.add_field("parent_id", DataType.VARCHAR, max_length=128)
        schema.add_field("parent_text", DataType.VARCHAR, max_length=65535)
        schema.add_field("doc_title", DataType.VARCHAR, max_length=255)
        schema.add_field("source", DataType.VARCHAR, max_length=255)

        index_params = self.client.prepare_index_params()
        index_params.add_index(
            field_name="dense", index_type="IVF_FLAT",
            metric_type="IP", params={"nlist": 128},
        )
        index_params.add_index(
            field_name="sparse", index_type="SPARSE_INVERTED_INDEX",
            metric_type="IP", params={"drop_ratio_build": 0.2},
        )

        self.client.create_collection(
            collection_name=self.collection,
            schema=schema,
            index_params=index_params,
        )
        logger.info(f"集合 {self.collection} 创建完成")

    # ---------------- 写入 ----------------
    def insert(self, chunks: List[Dict], dense: List[List[float]], sparse: List[Dict[int, float]]) -> int:
        rows = []
        for c, d, s in zip(chunks, dense, sparse):
            rows.append({
                "id": int(c["id"]),
                "dense": d,
                "sparse": s,
                "text": str(c["text"])[:8192],
                "parent_id": str(c["parent_id"])[:128],
                "parent_text": str(c["parent_text"])[:65535],
                "doc_title": str(c["doc_title"])[:255],
                "source": str(c["source"])[:255],
            })
        res = self.client.insert(collection_name=self.collection, data=rows)
        logger.info(f"写入 {res.get('insert_count', len(rows))} 条")
        return int(res.get("insert_count", len(rows)))

    # ---------------- 检索 ----------------
    def _ensure_loaded(self) -> None:
        """Milvus Lite 重建后集合会处于 released，检索前必须 load。"""
        try:
            self.client.load_collection(self.collection)
        except Exception as e:                       # noqa: BLE001
            logger.warning(f"load_collection 失败（可能已加载）：{e}")

    def dense_search(self, dense: List[float], limit: int = 20,
                     expr: str | None = None) -> List[Dict]:
        """只走向量的基线检索，用于评估对比。expr 支持按 doc_title 前缀过滤。"""
        self._ensure_loaded()
        kwargs = {}
        if expr:
            kwargs["filter"] = expr
        results = self.client.search(
            collection_name=self.collection,
            data=[dense],
            anns_field="dense",
            search_params={"metric_type": "IP", "params": {"nprobe": 10}},
            limit=limit,
            output_fields=["text", "parent_id", "parent_text", "doc_title", "source"],
            **kwargs,
        )
        hits = results[0] if results else []
        return [
            {
                "id": h.get("id"),
                "score": float(h.get("distance", 0.0)),
                "text": h["entity"].get("text", ""),
                "parent_id": h["entity"].get("parent_id", ""),
                "parent_text": h["entity"].get("parent_text", ""),
                "doc_title": h["entity"].get("doc_title", ""),
                "source": h["entity"].get("source", ""),
            }
            for h in hits
        ]

    def hybrid_search(
        self,
        dense: List[float],
        sparse: Dict[int, float],
        dense_limit: int,
        sparse_limit: int,
        fusion_limit: int,
        fusion: str = "weighted",
        dense_weight: float = 1.0,
        sparse_weight: float = 0.7,
        rrf_k: int = 60,
        expr: str | None = None,
    ) -> List[Dict]:
        """稠密 + 稀疏双路召回，融合后返回。"""
        from pymilvus import AnnSearchRequest, RRFRanker, WeightedRanker

        self._ensure_loaded()
        dense_req = AnnSearchRequest(
            data=[dense], anns_field="dense",
            param={"metric_type": "IP", "params": {"nprobe": 10}},
            limit=dense_limit, expr=expr or "",
        )
        sparse_req = AnnSearchRequest(
            data=[sparse], anns_field="sparse",
            param={"metric_type": "IP"},
            limit=sparse_limit, expr=expr or "",
        )

        ranker = (
            RRFRanker(k=rrf_k)
            if fusion == "rrf"
            else WeightedRanker(dense_weight, sparse_weight)
        )

        results = self.client.hybrid_search(
            collection_name=self.collection,
            reqs=[dense_req, sparse_req],
            ranker=ranker,
            limit=fusion_limit,
            output_fields=["text", "parent_id", "parent_text", "doc_title", "source"],
        )
        hits = results[0] if results else []
        return [
            {
                "id": h.get("id"),
                "score": float(h.get("distance", 0.0)),
                "text": h["entity"].get("text", ""),
                "parent_id": h["entity"].get("parent_id", ""),
                "parent_text": h["entity"].get("parent_text", ""),
                "doc_title": h["entity"].get("doc_title", ""),
                "source": h["entity"].get("source", ""),
            }
            for h in hits
        ]
