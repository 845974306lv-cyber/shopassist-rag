# -*- coding: utf-8 -*-
"""统计业务库各表行数 + 检查 Redis 是否可用。"""
import os
import sqlite3

DB = "data/app.db"
print("DB 文件:", DB, os.path.getsize(DB) // 1024, "KB")
conn = sqlite3.connect(DB)
tables = [r[0] for r in conn.execute(
    "select name from sqlite_master where type='table' order by name")]
total = 0
for t in tables:
    n = conn.execute(f'select count(*) from "{t}"').fetchone()[0]
    total += n
    print(f"  {t:24s} {n}")
print("合计行数:", total)

try:
    import redis
    r = redis.Redis(host="127.0.0.1", port=6379, db=0, socket_connect_timeout=2)
    r.ping()
    print("Redis: 已连接, dbsize =", r.dbsize())
except Exception as e:                     # noqa: BLE001
    print("Redis: 未启动/不可用 ->", type(e).__name__)
