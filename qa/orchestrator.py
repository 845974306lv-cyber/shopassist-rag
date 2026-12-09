# -*- coding: utf-8 -*-
"""总调度：路由 → 改写 → 检索 → 生成。

对外只有一个入口，Web 层和命令行共用，避免逻辑分叉。
"""
from __future__ import annotations

from typing import Dict, Iterator, List, Optional

from base import Config, logger
from qa.generator import Generator
from qa.rewriter import Rewriter
from qa.router import Router
from retrieval.pipeline import RetrievalPipeline


class ShopAssist:
    def __init__(self) -> None:
        self.conf = Config()
        self.router = Router()
        self.generator = Generator()
        self.rewriter = Rewriter(client=self.generator.client)
        self.pipeline = RetrievalPipeline()

    # ---------------- 多 query 结果合并 ----------------
    @staticmethod
    def merge_hits(result_sets: List[List[dict]]) -> List[dict]:
        """把多个子问题的检索结果合并，同一个父块只留分数最高的一条。"""
        best: Dict[str, dict] = {}
        for hits in result_sets:
            for h in hits:
                pid = h.get("parent_id") or f"id:{h.get('id')}"
                if pid not in best or h.get("score", 0) > best[pid].get("score", 0):
                    best[pid] = h
        return sorted(best.values(), key=lambda x: x.get("score", 0), reverse=True)

    # ---------------- 流式问答 ----------------
    def stream(
        self,
        query: str,
        history: Optional[List[dict]] = None,
        session_id: str = "",
        retrieval_mode: str = "hybrid_rerank",
    ) -> Iterator[dict]:
        """产出事件：{"type": "meta"|"sources"|"token"|"done", ...}"""
        # 1. 路由
        route = self.router.handle(query)
        if route.kind in ("greeting", "order") and route.reply:
            yield {"type": "meta", "route": route.kind}
            yield {"type": "token", "content": route.reply}
            yield {"type": "done", "answer": route.reply}
            return

        # 2. 改写（可能拆成多个子问题，带多轮历史做指代消解）
        queries = self.rewriter.rewrite(route.query or query, history)
        yield {"type": "meta", "route": "policy", "queries": queries}

        # 3. 检索 + 合并（retrieval_mode 支持 A/B）
        result_sets = [self.pipeline.retrieve(q, mode=retrieval_mode) for q in queries]
        hits = self.merge_hits(result_sets)
        if not hits:
            msg = "没有检索到相关的售后政策，请换个说法，或联系人工客服。"
            yield {"type": "token", "content": msg}
            yield {"type": "done", "answer": msg}
            return

        hits = hits[: self.conf.TOP_K]
        yield {
            "type": "sources",
            "sources": [
                {"title": h.get("doc_title"), "source": h.get("source"),
                 "section": h.get("parent_id"), "score": h.get("rerank_score", h.get("score"))}
                for h in hits
            ],
        }

        # 4. 生成
        context = self.pipeline.format_context(hits)
        collected = ""
        for token in self.generator.stream(query, context, history):
            collected += token
            yield {"type": "token", "content": token}
        yield {"type": "done", "answer": collected}

    # ---------------- 非流式（命令行/评估用） ----------------
    def ask(self, query: str, history: Optional[List[dict]] = None) -> dict:
        route = self.router.handle(query)
        if route.kind in ("greeting", "order") and route.reply:
            return {"answer": route.reply, "route": route.kind, "sources": []}

        queries = self.rewriter.rewrite(route.query or query, history)
        result_sets = [self.pipeline.retrieve(q) for q in queries]
        hits = self.merge_hits(result_sets)[: self.conf.TOP_K]
        if not hits:
            return {"answer": "没有检索到相关政策。", "route": "policy", "sources": []}

        context = self.pipeline.format_context(hits)
        answer = self.generator.answer(query, context, history)
        return {
            "answer": answer,
            "route": "policy",
            "sources": [{"title": h.get("doc_title"), "source": h.get("source")} for h in hits],
            "hits": hits,
        }
