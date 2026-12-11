# -*- coding: utf-8 -*-
"""配置加载：把 config.ini 读成一个对象，代码里用 conf.xxx 取值。

设计要点：
1. 所有路径都转成绝对路径，避免"在哪个目录启动"影响结果；
2. 密钥支持用环境变量覆盖（LLM_API_KEY），方便不把 key 写进文件；
3. 类型转换放在这里做，业务代码拿到的就是 int/float/bool。
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

# 项目根目录（本文件在 base/ 下，所以上两级）
ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.ini"


class Config:
    """配置文件的对象化封装。"""

    def __init__(self, path: str | Path = CONFIG_PATH) -> None:
        parser = configparser.ConfigParser()
        if not Path(path).exists():
            raise FileNotFoundError(f"配置文件不存在: {path}")
        parser.read(path, encoding="utf-8-sig")      # 兼容记事本保存的 BOM
        # 本地覆盖文件（不进 Git）：放真实 Key、个人端口等
        local = Path(path).parent / "config.local.ini"
        if local.exists():
            parser.read(local, encoding="utf-8-sig")
        self._p = parser

        # ---------- Milvus ----------
        self.MILVUS_HOST = self._get("milvus", "host")
        self.MILVUS_PORT = self._getint("milvus", "port")
        self.MILVUS_DB = self._get("milvus", "db_name")
        self.COLLECTION = self._get("milvus", "collection_name")

        # ---------- 检索后端 ----------
        self.BACKEND = self._get("retrieval_backend", "mode", "auto").lower()

        # ---------- MySQL ----------
        self.MYSQL_HOST = self._get("mysql", "host")
        self.MYSQL_PORT = self._getint("mysql", "port")
        self.MYSQL_USER = self._get("mysql", "user")
        self.MYSQL_PASSWORD = self._get("mysql", "password")
        self.MYSQL_DB = self._get("mysql", "database")

        # ---------- 业务库（订单/工单/对话） ----------
        self.DB_PATH = os.getenv("SHOPASSIST_DB") or self._get("db", "sqlite_path", "data/app.db")
        force_sqlite = os.getenv("SHOPASSIST_USE_SQLITE") == "1"
        self.DB_URL = "" if force_sqlite else (
            os.getenv("SHOPASSIST_DB_URL") or self._get("db", "url", ""))

        # ---------- Redis 缓存 ----------
        self.REDIS_ENABLED = self._getbool("redis", "enabled", True)
        self.REDIS_HOST = self._get("redis", "host", "127.0.0.1")
        self.REDIS_PORT = self._getint("redis", "port", 6379)
        self.REDIS_PASSWORD = self._get("redis", "password", "")
        self.REDIS_DB = self._getint("redis", "db", 0)

        # ---------- 登录鉴权 ----------
        self.AUTH_SECRET = os.getenv("AUTH_SECRET") or self._get("auth", "secret", "shopassist-demo-secret")
        self.AUTH_EXPIRE_HOURS = self._getint("auth", "expire_hours", 12)

        # ---------- 工单自动化 ----------
        self.AUTO_ENABLED = self._getbool("automation", "enabled", True)
        self.AUTO_MAX_AMOUNT = self._getfloat("automation", "max_amount", 200.0)

        # ---------- 高德 POI（可选） ----------
        self.AMAP_KEY = os.getenv("AMAP_KEY") or self._get("amap", "key", "")

        # ---------- LLM ----------
        self.LLM_BASE_URL = self._get("llm", "base_url")
        # 环境变量优先，避免把密钥提交到仓库
        self.LLM_API_KEY = os.getenv("LLM_API_KEY") or self._get("llm", "api_key")
        self.LLM_MODEL = self._get("llm", "model")
        self.LLM_TEMPERATURE = self._getfloat("llm", "temperature")
        self.LLM_MAX_TOKENS = self._getint("llm", "max_tokens")

        # ---------- Embedding ----------
        # 支持环境变量覆盖，方便 Docker/CI 换模型路径
        self.BGE_M3_PATH = os.getenv("BGE_M3_PATH") or self._get("embedding", "bge_m3_path")
        self.RERANKER_PATH = os.getenv("RERANKER_PATH") or self._get("embedding", "reranker_path")
        self.USE_FP16 = self._getbool("embedding", "use_fp16")

        # ---------- 分块 ----------
        self.PARENT_SIZE = self._getint("chunk", "parent_size")
        self.CHILD_SIZE = self._getint("chunk", "child_size")
        self.CHUNK_OVERLAP = self._getint("chunk", "overlap")

        # ---------- 检索 ----------
        self.DENSE_LIMIT = self._getint("retrieval", "dense_limit")
        self.SPARSE_LIMIT = self._getint("retrieval", "sparse_limit")
        self.FUSION_LIMIT = self._getint("retrieval", "fusion_limit")
        self.TOP_K = self._getint("retrieval", "top_k")
        self.DENSE_WEIGHT = self._getfloat("retrieval", "dense_weight")
        self.SPARSE_WEIGHT = self._getfloat("retrieval", "sparse_weight")
        self.FUSION = self._get("retrieval", "fusion")
        self.RRF_K = self._getint("retrieval", "rrf_k")

        # ---------- 重排 ----------
        self.RERANK_ENABLED = self._getbool("rerank", "enabled")
        self.RERANK_BATCH = self._getint("rerank", "batch_size")
        self.RERANK_LIMIT = self._getint("rerank", "limit", 8)

        # ---------- 应用 ----------
        self.APP_HOST = self._get("app", "host")
        self.APP_PORT = self._getint("app", "port")

        # ---------- 派生路径 ----------
        self.DATA_DIR = ROOT / "data"
        self.RAW_DIR = self.DATA_DIR / "raw"
        self.LOG_DIR = ROOT / "logs"
        self.LOG_DIR.mkdir(parents=True, exist_ok=True)

    # ------- 小工具：读不到就给默认值，读得到就转类型 -------
    def _get(self, section: str, key: str, default: str = "") -> str:
        try:
            return self._p.get(section, key).strip()
        except (configparser.NoSectionError, configparser.NoOptionError):
            return default

    def _getint(self, section: str, key: str, default: int = 0) -> int:
        try:
            return int(float(self._get(section, key, str(default))))
        except ValueError:
            return default

    def _getfloat(self, section: str, key: str, default: float = 0.0) -> float:
        try:
            return float(self._get(section, key, str(default)))
        except ValueError:
            return default

    def _getbool(self, section: str, key: str, default: bool = False) -> bool:
        raw = self._get(section, key, str(default)).lower()
        return raw in ("1", "true", "yes", "on")
