# -*- coding: utf-8 -*-
"""轻量监控：请求计数、延迟统计、Prometheus 文本输出。

生产可直接换成 prometheus_client + Grafana；
这里用进程内计数器，零依赖，够演示“可观测性”这件事。
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict

_started_at = time.time()
_lock = threading.Lock()
_requests: dict[tuple[str, int], int] = defaultdict(int)   # (path, status) -> count
_latency_sum_ms: dict[str, float] = defaultdict(float)      # path -> 总耗时
_latency_count: dict[str, int] = defaultdict(int)           # path -> 次数
_inflight = 0


def record(path: str, status: int, elapsed_ms: float) -> None:
    global _inflight
    with _lock:
        _requests[(path, status)] += 1
        _latency_sum_ms[path] += elapsed_ms
        _latency_count[path] += 1


def inc_inflight(delta: int) -> None:
    global _inflight
    with _lock:
        _inflight = max(0, _inflight + delta)


def snapshot() -> dict:
    with _lock:
        total = sum(_requests.values())
        errors = sum(v for (p, s), v in _requests.items() if s >= 500)
        return {
            "uptime_seconds": int(time.time() - _started_at),
            "requests_total": total,
            "requests_5xx": errors,
            "inflight": _inflight,
            "avg_latency_ms": round(
                sum(_latency_sum_ms.values()) / max(sum(_latency_count.values()), 1), 2
            ),
        }


def prometheus_text() -> str:
    """符合 Prometheus 文本格式，可直接被 scrape。"""
    lines = [
        "# HELP shopassist_uptime_seconds 进程运行时长",
        "# TYPE shopassist_uptime_seconds gauge",
        f"shopassist_uptime_seconds {int(time.time() - _started_at)}",
        "# HELP shopassist_requests_total 请求总数",
        "# TYPE shopassist_requests_total counter",
    ]
    with _lock:
        for (path, status), count in sorted(_requests.items()):
            lines.append(f'shopassist_requests_total{{path="{path}",status="{status}"}} {count}')
        lines.append("# HELP shopassist_request_duration_ms_sum 请求耗时总和")
        lines.append("# TYPE shopassist_request_duration_ms_sum counter")
        for path, total in sorted(_latency_sum_ms.items()):
            lines.append(f'shopassist_request_duration_ms_sum{{path="{path}"}} {total:.1f}')
        lines.append("# HELP shopassist_inflight_requests 处理中的请求数")
        lines.append("# TYPE shopassist_inflight_requests gauge")
        lines.append(f"shopassist_inflight_requests {_inflight}")
    return "\n".join(lines) + "\n"
