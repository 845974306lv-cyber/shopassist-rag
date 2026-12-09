# -*- coding: utf-8 -*-
"""BM25 快通道 · 逐行可运行 demo

目的：把老师项目里 `mysql_qa/retrieval/bm25_search.py` 的每一步拆开，
      打印中间结果，让你亲眼看到：
      分词 → BM25 打分 → softmax → argmax → 阈值判断 → 返回答案。

运行：
    python -m scripts.demo_bm25_steps
（在项目根目录下运行，需要 rank_bm25、jieba、numpy）
"""
from __future__ import annotations

import numpy as np

try:
    import jieba
except ImportError:                     # 没装就给个友好的提示
    raise SystemExit("请先安装 jieba：pip install jieba")

try:
    from rank_bm25 import BM25Okapi
except ImportError:
    raise SystemExit("请先安装 rank_bm25：pip install rank_bm25")


# ---------------------------------------------------------------
# 0. 模拟一张 FAQ 表（真实项目里这张表在 MySQL 的 jpkb 表）
#    question = 标准问题，answer = 标准答案
# ---------------------------------------------------------------
FAQ = [
    ("Windows 如何安装 Redis", "下载 zip，解压后执行 redis-server.exe。"),
    ("Redis 怎么连接数据库", "用 redis-cli -h 127.0.0.1 -p 6379 连接。"),
    ("MySQL 忘记密码怎么办", "停服务，跳过权限表启动，再用 ALTER USER 改密码。"),
    ("发票怎么开", "订单详情 → 申请开票 → 填写抬头 → 提交。"),
    ("退款多久到账", "原路退回，支付宝/微信 1-3 个工作日。"),
    ("课程可以换老师吗", "开课后 7 天内可申请一次，联系班主任。"),
    ("AI 课程的学费是多少", "以官网当期价格为准，可咨询课程顾问。"),
    ("怎么预约试听", "官网留下手机号，顾问会在 24 小时内联系。"),
]

QUESTIONS = [q for q, _ in FAQ]
ANSWERS = {q: a for q, a in FAQ}


def tokenize(text: str) -> list[str]:
    """项目里的 preprocess_text 就是这一行；这里额外过滤掉纯空格，输出更干净。"""
    return [t for t in jieba.lcut(text.lower()) if t.strip()]


def softmax(scores: np.ndarray) -> np.ndarray:
    """项目里的 _softmax：先减最大值防溢出，再归一化。"""
    exp = np.exp(scores - np.max(scores))
    return exp / exp.sum()


def run_query(query: str, threshold: float = 0.85) -> None:
    print("\n" + "=" * 70)
    print(f"用户提问：{query}")
    print("=" * 70)

    # 第 1 步：分词（jieba.lcut）
    q_tokens = tokenize(query)
    print(f"1) 分词结果     : {q_tokens}")

    # 第 2 步：BM25 打分（rank_bm25 的 get_scores）
    scores = bm25.get_scores(q_tokens)
    print(f"2) BM25 原始分数: {np.round(scores, 3)}   （每个 FAQ 一个分数）")
    print(f"   最高原始分    : {scores.max():.3f}")

    # 第 3 步：softmax 归一化
    probs = softmax(scores)
    print(f"3) softmax 后   : {np.round(probs, 3)}   （和为 {probs.sum():.3f}）")

    # 第 4 步：argmax 取最高分下标
    best_idx = int(probs.argmax())
    best_score = float(probs[best_idx])
    print(f"4) argmax 下标  : {best_idx}")
    print(f"   对应 FAQ     : {QUESTIONS[best_idx]}")
    print(f"   置信度       : {best_score:.3f}")

    # 第 5 步：阈值判断
    print(f"5) 阈值判断     : {best_score:.3f} >= {threshold} ? "
          f"{'命中，直接返回 FAQ 答案' if best_score >= threshold else '不命中，转 RAG'}")

    if best_score >= threshold:
        print(f"6) 返回答案     : {ANSWERS[QUESTIONS[best_idx]]}")
    else:
        print("6) 返回         : (None, True)  → 交给 RAG 主通道")


if __name__ == "__main__":
    # 建索引：把每个问题分词，得到二维列表
    corpus = [tokenize(q) for q in QUESTIONS]
    bm25 = BM25Okapi(corpus)
    print(f"已建立 BM25 索引：{len(corpus)} 条 FAQ")
    print("分词示例：", corpus[0])

    # 三个典型问题
    run_query("Windows 如何安装 Redis")     # 几乎原句 → 应该高分
    run_query("redis 怎么安装")             # 换了说法 → 分数中等
    run_query("发票怎么开")                 # 另一条 FAQ

    # 演示：阈值降低后，中等分数也会命中
    print("\n\n>>> 把阈值从 0.85 降到 0.45，再问一次「redis 怎么安装」：")
    run_query("redis 怎么安装", threshold=0.45)
