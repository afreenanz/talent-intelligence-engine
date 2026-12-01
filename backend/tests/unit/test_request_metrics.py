from app.core.metrics import LATENCY_WINDOW, RequestMetrics


def test_counts_by_status_class_and_error_rate() -> None:
    m = RequestMetrics()
    for status in (200, 201, 304, 404, 422, 500, 503):
        m.record("GET", "/x", status, 10.0)
    snap = m.snapshot()
    (row,) = snap["routes"]
    assert (row["status_2xx"], row["status_3xx"], row["status_4xx"], row["status_5xx"]) == (
        2,
        1,
        2,
        2,
    )
    assert snap["requests"] == 7 and snap["client_errors"] == 2 and snap["server_errors"] == 2
    assert snap["server_error_rate"] == round(2 / 7, 4)


def test_routes_sorted_by_traffic_and_latency_percentiles_use_a_window() -> None:
    m = RequestMetrics()
    m.record("POST", "/a", 200, 1.0)
    for i in range(LATENCY_WINDOW + 100):
        m.record("GET", "/b", 200, float(i))
    busiest, quiet = m.snapshot()["routes"]
    assert busiest["route"] == "/b" and quiet["route"] == "/a"
    assert busiest["requests"] == LATENCY_WINDOW + 100  # counts are all-time
    assert busiest["p50_ms"] >= 100  # percentiles only see the last LATENCY_WINDOW requests


def test_empty_and_reset() -> None:
    m = RequestMetrics()
    assert m.snapshot()["server_error_rate"] == 0.0 and m.snapshot()["routes"] == []
    m.record("GET", "/x", 500, 1.0)
    m.reset()
    assert m.snapshot()["requests"] == 0
