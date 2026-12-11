# -*- coding: utf-8 -*-
"""检索总流程：编码 → 双路召回 → 父块去重 → 精排 → 返回上下文。

支持三种模式，用于评估对比：
- dense         只走向量
- hybrid        稠密 + 稀疏（RRF/加权融合）
- hybrid_rerank 混合 + reranker（默认）
"""
from __future__ import annotations

from typing import Dict, List, Optional

from base import Config, logger
from retrieval.embedder import BGEM3Embedder
from retrieval.milvus_store import MilvusStore
from retrieval.rerank import Reranker


class RetrievalPipeline:
    def __init__(self) -> None:
        self.conf = Config()
        self.embedder = BGEM3Embedder()
        self.store, self.backend = self._build_store()
        self.reranker: Optional[Reranker] = None
        if self.conf.RERANK_ENABLED:
            self.reranker = Reranker()

    def _build_store(self):
        """按配置选择后端：auto 先试 Milvus，失败退回本地索引。"""
        mode = getattr(self.conf, "BACKEND", "auto")
        uri = (self.conf._get("milvus", "uri", "") or "").strip()   # noqa: SLF001
        is_lite = bool(uri) and (uri.endswith(".db") or uri.startswith("data"))
        if mode in ("auto", "milvus"):
            # Lite 模式直接连本地文件；服务模式先做端口探测
            available = is_lite or self._port_open(self.conf.MILVUS_HOST, self.conf.MILVUS_PORT)
            if available:
                try:
                    store = MilvusStore()
                    if not store.has_collection():
                        raise RuntimeError("集合不存在")
                    logger.info("检索后端：Milvus")
                    return store, "milvus"
                except Exception as e:
                    if mode == "milvus":
                        raise
                    logger.warning(f"Milvus 不可用，改用本地索引：{e}")
            elif mode == "milvus":
                raise RuntimeError(f"Milvus 未启动：{self.conf.MILVUS_HOST}:{self.conf.MILVUS_PORT}")
            else:
                logger.warning("Milvus 端口未开放，改用本地索引")

        from retrieval.local_store import LocalStore
        store = LocalStore().load()
        logger.info("检索后端：本地索引")
        return store, "local"

    @staticmethod
    def _port_open(host: str, port: int, timeout: float = 1.5) -> bool:
        import socket

        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            return False

    # ---------- 父块去重 ----------
    @staticmethod
    def dedup_by_parent(hits: List[Dict]) -> List[Dict]:
        """同一个父块只保留分数最高的一条（结果已按分数降序）。"""
        seen = set()
        out = []
        for h in hits:
            pid = h.get("parent_id") or f"id:{h.get('id')}"
            if pid in seen:
                continue
            seen.add(pid)
            out.append(h)
        return out

    # ---------- 主入口 ----------
    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
        mode: str = "hybrid_rerank",
        category: Optional[str] = None,
    ) -> List[Dict]:
        top_k = top_k or self.conf.TOP_K
        dense, sparse = self.embedder.encode_query(query)

        # 类目过滤：先判类目，只在该类目里检索；结果不足再回退全库
        from retrieval.category import expr_for, infer_category

        cat = None
        expr = None
        if self.conf._get("retrieval", "category_filter", "false").lower() == "true":  # noqa: SLF001
            cat = category or infer_category(query)
            expr = expr_for(cat)

        def _search(expr_filter):
            # 过滤时放大候选池，避免合成文档占满前 20 条、人工文档进不来
            scale = 3 if expr_filter else 1
            if mode == "dense":
                return self.store.dense_search(dense, limit=self.conf.FUSION_LIMIT * scale,
                                               expr=expr_filter)
            return self.store.hybrid_search(
                dense=dense,
                sparse=sparse,
                dense_limit=self.conf.DENSE_LIMIT * scale,
                sparse_limit=self.conf.SPARSE_LIMIT * scale,
                fusion_limit=self.conf.FUSION_LIMIT * scale,
                fusion=self.conf.FUSION,
                dense_weight=self.conf.DENSE_WEIGHT,
                sparse_weight=self.conf.SPARSE_WEIGHT,
                rrf_k=self.conf.RRF_K,
                expr=expr_filter,
            )

        hits = _search(expr)
        if cat and len(hits) < top_k:
            logger.info(f"[retrieval] 类目 {cat} 命中不足，回退全库检索")
            hits = _search(None)

        hits = self.dedup_by_parent(hits)
        logger.info(f"[retrieval:{mode}] 召回 {len(hits)} 条（去重后）")

        # 精排前先给人工文档加权，避免它们被同质化合成文档挤出候选
        for h in hits:
            src = str(h.get("source") or "").split("/")[-1]
            if src in self.HUMAN_SOURCES:
                h["score"] = float(h.get("score", 0) or 0) + 0.3
        hits.sort(key=lambda x: float(x.get("score", 0) or 0), reverse=True)

        if mode == "hybrid_rerank" and self.reranker is not None:
            # 只对前 N 条精排：CPU 上 20 条 × 多题会很慢
            hits = self.reranker.rerank(query, hits[: self.conf.RERANK_LIMIT], top_k)
        else:
            hits = hits[: max(top_k * 4, top_k)]

        hits = self._boost_human_and_diversify(hits, top_k)

        # 给生成用的上下文：优先用父块（完整），否则用子块
        for h in hits:
            h["context"] = (h.get("parent_text") or h.get("text") or "").strip()
        return hits

    # 人工撰写的 16 篇政策文档：检索时给一点加权，避免被同质化合成语料挤掉
    HUMAN_SOURCES = {
        "refund.md", "return-exchange.md", "shipping-fee.md", "logistics.md",
        "invoice.md", "price-protection.md", "special-categories.md", "dispute.md",
        "membership.md", "coupon.md", "presale.md", "trade-in.md",
        "installation.md", "delivery-compensation.md", "account-security.md",
        "review-rules.md",
    }

    def _boost_human_and_diversify(self, hits: List[Dict], top_k: int) -> List[Dict]:
        """人工文档 +0.2 分；同一标题（去掉场景后缀）最多保留 2 条。"""
        for h in hits:
            src = str(h.get("source") or "").split("/")[-1]
            if src in self.HUMAN_SOURCES:
                h["score"] = float(h.get("score", 0) or 0) + 0.2
        hits = sorted(hits, key=lambda x: float(x.get("score", 0) or 0), reverse=True)

        out: List[Dict] = []
        count: dict[str, int] = {}
        for h in hits:
            key = str(h.get("doc_title") or "").split("（")[0]
            if count.get(key, 0) >= 2:
                continue
            count[key] = count.get(key, 0) + 1
            out.append(h)
            if len(out) >= top_k:
                break
        return out

    @staticmethod
    def format_context(hits: List[Dict], max_chars: int = 1200) -> str:
        """把命中的文档拼成给 LLM 的上下文，带编号和来源。"""
        blocks = []
        for i, h in enumerate(hits, 1):
            ctx = h["context"][:max_chars]
            blocks.append(
                f"【资料{i}】来源：{h.get('doc_title', '')} / {h.get('source', '')}\n{ctx}"
            )
        return "\n\n".join(blocks)
