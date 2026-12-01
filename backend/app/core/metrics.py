"""In-process request metrics: counts by route and status class, recent latencies, error rate.

Why this and not Prometheus: one API process, one admin, no monitoring stack to run. The numbers
answer "is anything failing right now?" on the admin page without new infrastructure.

Limits, stated where they're shown: counts start at process start (a restart resets them), each
process counts only its own requests, and latency percentiles use the last LATENCY_WINDOW requests
per route. Routes are recorded by their template (`/api/v1/jobs/{job_id}`), not the raw path, so
ids don't create unbounded keys; requests that match no route are grouped as `(unmatched)`.
"""

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

LATENCY_WINDOW = 500
UNMATCHED = "(unmatched)"


@dataclass
class _Route:
    by_class: dict[str, int] = field(
        default_factory=lambda: {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
    )
    latencies: deque[float] = field(default_factory=lambda: deque(maxlen=LATENCY_WINDOW))


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


class RequestMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._routes: dict[tuple[str, str], _Route] = {}
        self.started_at = datetime.now(UTC)
        self._started = time.monotonic()

    def record(self, method: str, route: str, status: int, duration_ms: float) -> None:
        cls = f"{min(max(status // 100, 2), 5)}xx"
        with self._lock:
            r = self._routes.setdefault((method, route), _Route())
            r.by_class[cls] += 1
            r.latencies.append(duration_ms)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            routes = [
                (m, path, dict(r.by_class), list(r.latencies))
                for (m, path), r in self._routes.items()
            ]
        rows: list[dict[str, Any]] = [
            {
                "method": m,
                "route": path,
                "requests": sum(by_class.values()),
                **{f"status_{k}": v for k, v in by_class.items()},
                "p50_ms": _percentile(lat, 0.50),
                "p95_ms": _percentile(lat, 0.95),
            }
            for m, path, by_class, lat in routes
        ]
        rows.sort(key=lambda x: -x["requests"])
        total = sum(r["requests"] for r in rows)
        server = sum(r["status_5xx"] for r in rows)
        return {
            "since": self.started_at,
            "uptime_seconds": int(time.monotonic() - self._started),
            "requests": total,
            "client_errors": sum(r["status_4xx"] for r in rows),
            "server_errors": server,
            "server_error_rate": round(server / total, 4) if total else 0.0,
            "routes": rows,
        }

    def reset(self) -> None:
        with self._lock:
            self._routes.clear()
            self.started_at = datetime.now(UTC)
            self._started = time.monotonic()


metrics = RequestMetrics()
