# -*- coding: utf-8 -*-
"""命令行问答，用于快速验证检索与生成（不启动 Web）。

用法：
    python -m scripts.chat
"""
from __future__ import annotations

import sys

from qa.orchestrator import ShopAssist


def main() -> None:
    assist = ShopAssist()
    history = []
    print("ShopAssist 命令行问答，输入 exit 退出。")
    while True:
        try:
            q = input("\n你：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in ("exit", "quit"):
            break
        res = assist.ask(q, history=history)
        print(f"\n助手：{res['answer']}")
        if res.get("sources"):
            print("参考：" + "、".join(s["title"] for s in res["sources"]))
        history.append({"question": q, "answer": res["answer"]})


if __name__ == "__main__":
    sys.exit(main())
