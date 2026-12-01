from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.metrics import UNMATCHED, metrics
from app.domains.auth.models import User
from tests.conftest import auth_header, register_and_login

URL = "/api/v1/ops/metrics"


def admin(client: TestClient, db: Session) -> dict[str, str]:
    h = auth_header(register_and_login(client, "admin@example.com"))
    user = db.scalar(select(User).where(User.email == "admin@example.com"))
    assert user is not None
    user.is_admin = True
    db.flush()
    return h


def test_metrics_are_admin_only(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers=auth_header(register_and_login(client))).status_code == 403


def test_requests_are_counted_by_route_template(client: TestClient, db_session: Session) -> None:
    h = admin(client, db_session)
    metrics.reset()
    client.get("/api/v1/jobs/00000000-0000-4000-8000-000000000001", headers=h)
    client.get("/api/v1/jobs/00000000-0000-4000-8000-000000000002", headers=h)
    client.get("/no/such/path")
    body = client.get(URL, headers=h).json()
    rows = {(r["method"], r["route"]): r for r in body["routes"]}
    job = rows[("GET", "/api/v1/jobs/{job_id}")]
    assert job["requests"] == 2 and job["status_4xx"] == 2  # both ids unknown: one row, not two
    assert rows[("GET", UNMATCHED)]["status_4xx"] == 1
    assert body["client_errors"] == 3 and body["server_errors"] == 0
    assert job["p50_ms"] is not None


def test_template_prefix_for_root_and_nested_routes(
    client: TestClient, db_session: Session
) -> None:
    h = admin(client, db_session)
    metrics.reset()
    client.get("/health/live")
    client.get("/api/v1/stats")
    client.get("/api/v1/agent/conversations/00000000-0000-4000-8000-000000000001", headers=h)
    routes = {r["route"] for r in client.get(URL, headers=h).json()["routes"]}
    assert {
        "/health/live",
        "/api/v1/stats",
        "/api/v1/agent/conversations/{conversation_id}",
    } <= routes
