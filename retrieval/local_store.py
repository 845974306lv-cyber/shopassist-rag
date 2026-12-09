# -*- coding: utf-8 -*-
"""本地向量索引（无需 Milvus）。

用途：
1. 没装 Milvus / Docker 时也能跑通检索与评估；
2. 小数据量（几千块以内）下速度足够，适合做实验对比；
3. 生产环境仍用 MilvusStore。

存储格式（data/index/）：
- dense.npy     float32 [N, 1024]
- sparse.json   [{token_id: weight}, ...]
- meta.jsonl    每行一个块的元数据（与向量行号一一对应）
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import numpy as np

from base import Config, logger


class LocalStore:
    def __init__(self, index_dir: Path | None = None) -> None:
        self.conf = Config()
        self.index_dir = Path(index_dir or (self.conf.DATA_DIR / "index"))
        self.dense: np.ndarray | None = None
        self.sparse: List[Dict[int, float]] = []
        self.meta: List[dict] = []

    # ---------- 持久化 ----------
    def exists(self) -> bool:
        return (self.index_dir / "dense.npy").exists() and (self.index_dir / "meta.jsonl").exists()

    def build(self, chunks: List[dict], dense: List[List[float]], sparse: List[Dict[int, float]]) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        arr = np.asarray(dense, dtype=np.float32)
        # 归一化，之后用内积 = 余弦相似度
        norms = np.linalg.norm(arr, axis=1, keepdims=True) + 1e-8
        arr = arr / norms
        np.save(self.index_dir / "dense.npy", arr)
        (self.index_dir / "sparse.json").write_text(
            json.dumps(sparse, ensure_ascii=False), encoding="utf-8"
        )
        with (self.index_dir / "meta.jsonl").open("w", encoding="utf-8") as f:
            for c in chunks:
                f.write(json.dumps({
                    "id": c["id"], "text": c["text"], "parent_id": c["parent_id"],
                    "parent_text": c["parent_text"], "doc_title": c["doc_title"],
                    "source": c["source"], "section": c.get("section", ""),
                }, ensure_ascii=False) + "\n")
        self.dense, self.sparse, self.meta = arr, sparse, chunks
        logger.info(f"本地索引已保存 {self.index_dir}（{len(chunks)} 条）")

    def load(self) -> "LocalStore":
        if not self.exists():
            raise FileNotFoundError(f"本地索引不存在: {self.index_dir}，请先运行 python -m ingestion.build_kb --backend local")
        self.dense = np.load(self.index_dir / "dense.npy")
        self.sparse = json.loads((self.index_dir / "sparse.json").read_text(encoding="utf-8"))
        self.meta = [
            json.loads(line) for line in
            (self.index_dir / "meta.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        logger.info(f"本地索引加载完成：{len(self.meta)} 条")
        return self

    # ---------- 检索 ----------
    @staticmethod
    def _norm_query(vec: List[float]) -> np.ndarray:
        v = np.asarray(vec, dtype=np.float32)
        return v / (np.linalg.norm(v) + 1e-8)

    def _dense_scores(self, dense: List[float]) -> np.ndarray:
        return self.dense @ self._norm_query(dense)

    def _sparse_scores(self, sparse: Dict[int, float]) -> np.ndarray:
        scores = np.zeros(len(self.sparse), dtype=np.float32)
        for i, doc in enumerate(self.sparse):
            s = 0.0
            for k, w in sparse.items():
                s += w * doc.get(k, 0.0)
            scores[i] = s
        return scores

    def _to_hits(self, idx_scores: List[tuple]) -> List[dict]:
        hits = []
        for i, score in idx_scores:
            m = self.meta[i]
            hits.append({
                "id": m["id"], "score": float(score), "text": m["text"],
                "parent_id": m["parent_id"], "parent_text": m["parent_text"],
                "doc_title": m["doc_title"], "source": m["source"],
            })
        return hits

    def dense_search(self, dense: List[float], limit: int = 20) -> List[dict]:
        scores = self._dense_scores(dense)
        order = np.argsort(-scores)[:limit]
        return self._to_hits([(int(i), float(scores[i])) for i in order])

    def hybrid_search(
        self, dense: List[float], sparse: Dict[int, float],
        dense_limit: int, sparse_limit: int, fusion_limit: int,
        fusion: str = "weighted", dense_weight: float = 1.0,
        sparse_weight: float = 0.7, rrf_k: int = 60,
    ) -> List[dict]:
        d = self._dense_scores(dense)
        s = self._sparse_scores(sparse)
        d_idx = list(np.argsort(-d)[:dense_limit])
        s_idx = list(np.argsort(-s)[:sparse_limit])

        if fusion == "rrf":
            # 倒数排名融合：只看名次
            fused: Dict[int, float] = {}
            for rank, i in enumerate(d_idx, 1):
                fused[int(i)] = fused.get(int(i), 0.0) + 1.0 / (rrf_k + rank)
            for rank, i in enumerate(s_idx, 1):
                fused[int(i)] = fused.get(int(i), 0.0) + 1.0 / (rrf_k + rank)
            ordered = sorted(fused.items(), key=lambda x: -x[1])[:fusion_limit]
        else:
            # 加权融合：先各自 min-max 归一再加权
            def norm(arr: np.ndarray, idx: List[int]) -> Dict[int, float]:
                vals = np.array([arr[i] for i in idx], dtype=np.float32)
                if len(vals) == 0:
                    return {}
                lo, hi = float(vals.min()), float(vals.max())
                span = (hi - lo) or 1.0
                return {int(i): float((arr[i] - lo) / span) for i in idx}

            dn, sn = norm(d, d_idx), norm(s, s_idx)
            fused = {}
            for i, v in dn.items():
                fused[i] = fused.get(i, 0.0) + dense_weight * v
            for i, v in sn.items():
                fused[i] = fused.get(i, 0.0) + sparse_weight * v
            ordered = sorted(fused.items(), key=lambda x: -x[1])[:fusion_limit]

        return self._to_hits(ordered)
