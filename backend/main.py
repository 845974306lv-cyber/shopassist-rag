# -*- coding: utf-8 -*-
"""应用入口：建表、灌演示数据、挂路由、托管前端。"""
from __future__ import annotations

from contextlib import asynccontextmanager
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from base import Config, logger
from backend.api import router
from backend.db import engine
from backend.models import Base
from backend.seed import seed
from backend import monitoring

conf = Config()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    seed()                       # 表为空时自动灌演示数据
    logger.info("业务库就绪")
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="ShopAssist 售后智能客服", version="2.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )
    app.include_router(router)
    app.mount("/static", StaticFiles(directory="static"), name="static")

    @app.middleware("http")
    async def timing_middleware(request: Request, call_next):
        """记录每个请求的耗时与状态码，供 /metrics 输出。"""
        start = time.perf_counter()
        monitoring.inc_inflight(1)
        try:
            response = await call_next(request)
        finally:
            monitoring.inc_inflight(-1)
        elapsed = (time.perf_counter() - start) * 1000
        path = request.url.path
        if path.startswith("/api") or path == "/":
            monitoring.record(path, response.status_code, elapsed)
        return response

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics():
        """Prometheus 抓取端点（生产可加 IP 白名单）。"""
        return monitoring.prometheus_text()

    @app.get("/")
    def index():
        return FileResponse("static/index.html")

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "2.0.0"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=conf.APP_HOST, port=conf.APP_PORT)
