# -*- coding: utf-8 -*-
"""应用入口（兼容旧命令 `python app.py`）。

真正的实现放在 backend/main.py，这里只负责导出 app。
"""
from backend.main import app   # noqa: F401

if __name__ == "__main__":
    import uvicorn

    from base import Config

    conf = Config()
    uvicorn.run("backend.main:app", host=conf.APP_HOST, port=conf.APP_PORT, reload=False)
