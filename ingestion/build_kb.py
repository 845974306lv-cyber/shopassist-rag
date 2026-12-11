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
from pathlib import Path

from base import Config, logger
from ingestion.chunker import build_chunks
from retrieval.embedder import BGEM3Embedder


def main() -> None:
    parser = argparse.ArgumentParser(description="ShopAssist 知识库构建")
    parser.add_argument("--backend", choices=["auto", "local", "milvus"], default=None)
    parser.add_argument("--rebuild", action="store_true", help="删除已有集合并重建（仅 milvus）")
    parser.add_argument("--limit", type=int, default=0, help="只入库前 N 个块（调试/快速验证）")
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
    if args.limit and args.limit < len(chunks):
        chunks = chunks[: args.limit]
        logger.info(f"按 --limit 截断为前 {len(chunks)} 个子块")

    # 2. 编码（带磁盘缓存，避免重复跑几小时）
    import hashlib
    import pickle

    texts = [str(c["text"]) for c in chunks]
    key = hashlib.md5(("||".join(texts)).encode("utf-8")).hexdigest()[:12]
    cache_dir = Path("data/index")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"emb_cache_{len(texts)}_{key}.pkl"
    if cache_file.exists():
        with cache_file.open("rb") as f:
            dense, sparse = pickle.load(f)
        logger.info(f"命中编码缓存：{cache_file.name}")
    else:
        embedder = BGEM3Embedder()
        dense, sparse = embedder.encode(texts)
        with cache_file.open("wb") as f:
            pickle.dump((dense, sparse), f)
        logger.info(f"编码完成并缓存：{len(dense)} 条稠密向量，维度 {len(dense[0])}")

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
