# -*- coding: utf-8 -*-
"""查询改写：把用户口语化的问题，改写成更适合检索的形式。

两种最常用的改写：
1. 指代消解：多轮对话里"它/这个/那个"需要补全主语；
2. 子问题拆分：一句话里问了多件事，拆开分别检索。

设计原则：
- 改写不改变用户意图，只换说法；
- LLM 调用失败时退回原问题，保证系统可用；
- 短句、无指代词的问题不做改写，省一次调用。
"""
from __future__ import annotations

import json
import re
from typing import List, Optional

from base import Config, logger

_REF_WORDS = re.compile(r"(它|这个|那个|该|此|上面|刚才)")
_MULTI_HINTS = re.compile(r"(和|以及|还有|对比|区别|分别|都)")


class Rewriter:
    def __init__(self, client=None) -> None:
        """client: OpenAI 兼容客户端，可选；不传则不启用改写。"""
        self.conf = Config()
        self.client = client

    # ---------- 指代消解 ----------
    def resolve_reference(self, query: str, history: Optional[List[dict]] = None) -> str:
        if not self.client or not history or not _REF_WORDS.search(query):
            return query
        history_text = "\n".join(
            f"用户：{h.get('question', '')}\n客服：{h.get('answer', '')[:200]}"
            for h in history[-3:]
        )
        prompt = (
            "把用户最后一句话改写成不依赖上下文也能独立检索的问题。"
            "只输出改写后的句子，不要解释。\n\n"
            f"对话历史：\n{history_text}\n\n用户最后一句：{query}"
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.conf.LLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=128,
                timeout=15,
            )
            rewritten = (resp.choices[0].message.content or "").strip()
            if rewritten and len(rewritten) <= 200:
                logger.info(f"指代消解: {query} -> {rewritten}")
                return rewritten
        except Exception as e:
            logger.warning(f"指代消解失败，退回原问题: {e}")
        return query

    # ---------- 子问题拆分 ----------
    def split_subquestions(self, query: str, max_parts: int = 3) -> List[str]:
        if not self.client or len(query) < 12 or not _MULTI_HINTS.search(query):
            return [query]
        prompt = (
            "把下面这个复杂问题拆成互相独立的简单问题，最多 3 个。"
            '只输出 JSON 数组，例如 ["问题1","问题2"]，不要解释。\n'
            f"问题：{query}"
        )
        try:
            resp = self.client.chat.completions.create(
                model=self.conf.LLM_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=200,
                timeout=15,
            )
            raw = (resp.choices[0].message.content or "").strip()
            m = re.search(r"\[.*\]", raw, re.S)
            if not m:
                return [query]
            parts = json.loads(m.group(0))
            parts = [str(p).strip() for p in parts if str(p).strip()][:max_parts]
            if len(parts) >= 2:
                logger.info(f"子问题拆分: {query} -> {parts}")
                return parts
        except Exception as e:
            logger.warning(f"子问题拆分失败，退回原问题: {e}")
        return [query]

    # ---------- 统一入口 ----------
    def rewrite(self, query: str, history: Optional[List[dict]] = None) -> List[str]:
        """返回一个或多个用于检索的 query。"""
        q = self.resolve_reference(query, history)
        return self.split_subquestions(q)
