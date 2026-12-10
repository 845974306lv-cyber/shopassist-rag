# -*- coding: utf-8 -*-
"""生成：把检索到的资料 + 用户问题交给 LLM，流式输出答案。

Prompt 设计要点：
1. 只依据资料回答，资料没有就说不知道（减少幻觉）；
2. 要求标注引用编号，方便用户核对；
3. 客服语气：简洁、给步骤、不推诿。
"""
from __future__ import annotations

from typing import Iterator, List, Optional

from base import Config, logger

SYSTEM_PROMPT = (
    "你是电商平台的售后客服助手。回答要求：\n"
    "1. 只能依据【参考资料】回答，资料里没有的信息不要编造；\n"
    "2. 如果资料不足以回答，直接说“这个问题我暂时没有查到明确的规则，建议联系人工客服”，不要猜；\n"
    "3. 涉及时效、金额、比例时，必须与资料一致；\n"
    "4. 回答用简洁的中文，分点说明，必要时给出操作路径；\n"
    "5. 引用资料时用【资料1】【资料2】标注来源。"
)


class Generator:
    def __init__(self, client=None) -> None:
        self.conf = Config()
        self.client = client
        if self.client is None:
            from openai import OpenAI

            self.client = OpenAI(
                api_key=self.conf.LLM_API_KEY,
                base_url=self.conf.LLM_BASE_URL,
            )

    def _key_ready(self) -> bool:
        """Key 是否可用：空、占位符、含中文都视为未配置。"""
        key = (self.conf.LLM_API_KEY or "").strip()
        if not key or "请填写" in key:
            return False
        try:
            key.encode("ascii")          # 请求头只能放 ASCII
            return True
        except UnicodeEncodeError:
            return False

    def _not_ready_msg(self) -> str:
        return ("（未配置大模型 API Key，暂时无法生成回答。"
                "请在 config.ini 的 [llm] api_key 填入真实 Key，或用环境变量 LLM_API_KEY，"
                "然后重启服务。）")

    def _messages(self, query: str, context: str, history: Optional[List[dict]],
                  system: str | None = None) -> List[dict]:
        msgs = [{"role": "system", "content": system or SYSTEM_PROMPT}]
        for h in (history or [])[-3:]:
            msgs.append({"role": "user", "content": h.get("question", "")})
            msgs.append({"role": "assistant", "content": (h.get("answer", "") or "")[:300]})
        msgs.append({
            "role": "user",
            "content": f"【参考资料】\n{context}\n\n【用户问题】\n{query}",
        })
        return msgs

    def stream(self, query: str, context: str, history: Optional[List[dict]] = None,
               system: str | None = None) -> Iterator[str]:
        """流式生成，逐 token 产出。"""
        if not self._key_ready():
            yield self._not_ready_msg()
            return
        try:
            completion = self.client.chat.completions.create(
                model=self.conf.LLM_MODEL,
                messages=self._messages(query, context, history, system),
                temperature=self.conf.LLM_TEMPERATURE,
                max_tokens=self.conf.LLM_MAX_TOKENS,
                stream=True,
                timeout=60,
            )
            for chunk in completion:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as e:
            logger.error(f"LLM 调用失败: {e}")
            yield f"（生成失败：{e}）"

    def answer(self, query: str, context: str, history: Optional[List[dict]] = None,
               system: str | None = None) -> str:
        """非流式，评估和命令行用。"""
        if not self._key_ready():
            return self._not_ready_msg()
        try:
            resp = self.client.chat.completions.create(
                model=self.conf.LLM_MODEL,
                messages=self._messages(query, context, history, system),
                temperature=self.conf.LLM_TEMPERATURE,
                max_tokens=self.conf.LLM_MAX_TOKENS,
                timeout=60,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            logger.error(f"LLM 调用失败: {e}")
            return f"（生成失败：{e}）"
