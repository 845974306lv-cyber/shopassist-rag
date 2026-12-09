# -*- coding: utf-8 -*-
"""建库脚本：文档 → 切块 → BGE-M3 编码 → 写入 Milvus 或本地索引。

用法：
    python -m ingestion.build_kb                    # 按 config.ini 的 backend（默认 auto）
    python -m ingestion.build_kb --backend local    # 无 Docker 也能跑
    python -m ingestion.build_kb --backend milvus --rebuild
"""
from __future__ import annotations

import argparse
import time

from base import Config, logger
from ingestion.chunker import build_chunks
from retrieval.embedder import BGEM3Embedder


def main() -> None:
    parser = argparse.ArgumentParser(description="ShopAssist 知识库构建")
    parser.add_argument("--backend", choices=["auto", "local", "milvus"], default=None)
    parser.add_argument("--rebuild", action="store_true", help="删除已有集合并重建（仅 milvus）")
    args = parser.parse_args()

    conf = Config()
    backend = args.backend or getattr(conf, "BACKEND", "auto")
    t0 = time.time()

    # 1. 切块
    chunks = build_chunks(conf.RAW_DIR, conf.PARENT_SIZE, conf.CHILD_SIZE, conf.CHUNK_OVERLAP)
    logger.info(
        f"切块完成：{len(chunks)} 个子块，{len({c['parent_id'] for c in chunks})} 个父块，"
        f"{len({c['doc_id'] for c in chunks})} 篇文档"
    )
    if not chunks:
        logger.error("没有可入库的文档，请检查 data/raw/*.md")
        return

    # 2. 编码
    embedder = BGEM3Embedder()
    dense, sparse = embedder.encode([str(c["text"]) for c in chunks])
    logger.info(f"编码完成：{len(dense)} 条稠密向量，维度 {len(dense[0])}")

    # 3. 写入
    if backend in ("auto", "milvus"):
        try:
            from retrieval.milvus_store import MilvusStore

            store = MilvusStore()
            if args.rebuild:
                store.drop()
            store.ensure_collection()
            count = store.insert(chunks, dense, sparse)
            logger.info(f"Milvus 建库完成：{count} 条，耗时 {time.time() - t0:.1f}s")
            return
        except Exception as e:
            if backend == "milvus":
                raise
            logger.warning(f"Milvus 不可用，改走本地索引：{e}")

    from retrieval.local_store import LocalStore

    LocalStore().build(chunks, dense, sparse)
    logger.info(f"本地索引构建完成：{len(chunks)} 条，耗时 {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
