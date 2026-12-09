# -*- coding: utf-8 -*-
"""ingestion 包：分块与建库脚本。

注意：这里不 import 子模块，避免 `python -m ingestion.xxx` 触发重复导入警告。
使用时按需 `from ingestion.chunker import ...`。
"""
