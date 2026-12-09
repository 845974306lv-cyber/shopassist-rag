# -*- coding: utf-8 -*-
"""日志：控制台 + 文件双输出，格式统一，方便排查问题。"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from base.config import Config

_FMT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


def _build_logger() -> logging.Logger:
    conf = Config()
    logger = logging.getLogger("shopassist")
    if logger.handlers:          # 避免重复添加 handler
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(_FMT, datefmt="%Y-%m-%d %H:%M:%S")

    # 控制台
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    logger.addHandler(console)

    # 文件：单文件 5MB，保留 3 个备份
    file_handler = RotatingFileHandler(
        conf.LOG_DIR / "app.log", maxBytes=5 * 1024 * 1024,
        backupCount=3, encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    logger.propagate = False
    return logger


logger = _build_logger()
