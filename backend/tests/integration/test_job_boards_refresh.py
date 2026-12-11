"""refresh_boards against a real database, with the boards served by a mock transport."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import JobStatus
from app.domains.ingestion import service as ingestion
from app.domains.ingestion.boards import load_boards, refresh_boards
from app.domains.jobs.models import Job
from app.domains.search.deps import embedder_dependency
from app.domains.search.indexing import embed_jobs
from app.integrations.job_boards.common import Board
from app.main import app
from tests.conftest import auth_header, register_and_login
from tests.fakes import HashingEmbedder

pytestmark = pytest.mark.usefixtures("taxonomy")
FIX = Path(__file__).parents[1] / "fixtures"
GH = Board("greenhouse", "acme", "Acme")
LV = Board("lever", "acme", "Acme")


class Boards:
    """Serves board payloads by URL; tests change them between refreshes."""

    def __init__(self) -> None:
        self.greenhouse: Any = json.loads((FIX / "greenhouse_board.json").read_text())
        self.lever: Any = json.loads((FIX / "lever_site.json").read_text())
        self.down: set[str] = set()

    def client(self) -> httpx.Client:
        def handle(request: httpx.Request) -> httpx.Response:
            host = request.url.host
            if host in self.down:
                return httpx.Response(503)
            payload = self.greenhouse if "greenhouse" in host else self.lever
            return httpx.Response(200, json=payload)

        return httpx.Client(transport=httpx.MockTransport(handle))


def statuses(db: Session, source: str) -> dict[str, JobStatus]:
    rows = db.execute(select(Job.external_id, Job.status).where(Job.source == source))
    return {ext: status for ext, status in rows}


def test_refresh_imports_india_jobs_with_attribution(db_session: Session) -> None:
    boards = Boards()
    results = refresh_boards(db_session, [GH, LV], boards.client())
    assert [r.error for r in results] == [None, None]
    assert statuses(db_session, "greenhouse:acme") == {"101": "active", "103": "active"}
    assert statuses(db_session, "lever:acme") == {"aaaa-1": "active", "aaaa-3": "active"}
    job = db_session.scalars(select(Job).where(Job.external_id == "101")).one()
    assert job.city == "Bengaluru" and job.location_type == "hybrid"
    assert job.apply_url == "https://job-boards.greenhouse.io/acme/jobs/101"
    assert float(job.experience_min or 0) == 5
    skills = {js.skill.name for js in job.skills}
    assert {"Python", "PostgreSQL", "Kubernetes", "Docker"} <= skills  # extracted from the text


def test_a_job_that_leaves_the_board_is_closed_and_a_failing_board_is_left_alone(
    db_session: Session,
) -> None:
    boards = Boards()
    refresh_boards(db_session, [GH, LV], boards.client())
    boards.greenhouse["jobs"] = [j for j in boards.greenhouse["jobs"] if j["id"] != 103]
    boards.down.add("api.lever.co")
    results = refresh_boards(db_session, [GH, LV], boards.client())
    assert results[1].error == "lever:acme: HTTP 503"
    assert statuses(db_session, "greenhouse:acme") == {"101": "active", "103": "removed"}
    assert set(statuses(db_session, "lever:acme").values()) == {"active"}  # untouched


def test_a_board_with_no_india_jobs_left_closes_ours(db_session: Session) -> None:
    boards = Boards()
    refresh_boards(db_session, [GH], boards.client())
    boards.greenhouse["jobs"] = [j for j in boards.greenhouse["jobs"] if j["id"] == 102]  # US only
    (result,) = refresh_boards(db_session, [GH], boards.client())
    assert result.closed == 2
    assert set(statuses(db_session, "greenhouse:acme").values()) == {"removed"}


def test_refresh_is_idempotent(db_session: Session) -> None:
    boards = Boards()
    refresh_boards(db_session, [GH, LV], boards.client())
    again = refresh_boards(db_session, [GH, LV], boards.client())
    assert all(r.run and r.run.inserted == 0 and r.run.updated == 0 for r in again)


def test_board_list_file_is_valid() -> None:
    boards = load_boards(Path(__file__).parents[3] / "data" / "job_boards" / "boards_v1.json")
    assert len(boards) >= 30 and len({b.source for b in boards}) == len(boards)
    assert {b.ats for b in boards} == {"greenhouse", "lever"}


def test_search_labels_real_listings_and_can_show_only_them(
    db_session: Session, client: TestClient
) -> None:
    from datetime import UTC, datetime

    refresh_boards(db_session, [GH], Boards().client())
    ingestion.ingest(
        db_session,
        [
            {
                "external_id": "s1",
                "title": "Backend Engineer",
                "company": "Sample Co",
                "description": "Python and PostgreSQL services for payments, end to end.",
                "location": "Pune",
            }
        ],
        source="synthetic_v1",
        now=datetime.now(UTC),
    )
    emb = HashingEmbedder()
    embed_jobs(db_session, emb)
    app.dependency_overrides[embedder_dependency] = lambda: emb
    try:
        h = auth_header(register_and_login(client))
        both = client.post(
            "/api/v1/jobs/search", json={"query": "python backend"}, headers=h
        ).json()
        sources = {r["job"]["source"] for r in both["results"]}
        assert {"greenhouse:acme", "synthetic_v1"} <= sources
        real = client.post(
            "/api/v1/jobs/search",
            json={"query": "python backend", "filters": {"listing": "real"}},
            headers=h,
        ).json()["results"]
        assert real and all(r["job"]["source"] == "greenhouse:acme" for r in real)
        assert real[0]["job"]["apply_url"].startswith("https://job-boards.greenhouse.io/")
        sample = client.post(
            "/api/v1/jobs/search",
            json={"query": "python backend", "filters": {"listing": "sample"}},
            headers=h,
        ).json()["results"]
        assert [r["job"]["source"] for r in sample] == ["synthetic_v1"]
    finally:
        app.dependency_overrides.pop(embedder_dependency, None)


def test_source_scoping_keeps_real_jobs_out_of_labelled_evaluations(db_session: Session) -> None:
    """Evaluations retrieve with JobFilters(sources=[labelled corpus]); real jobs with the same
    words must not appear, or they would be scored as misses."""
    from datetime import UTC, datetime

    from app.domains.search.schemas import JobFilters
    from app.domains.search.service import retrieve_jobs

    refresh_boards(db_session, [GH], Boards().client())
    ingestion.ingest(
        db_session,
        [
            {
                "external_id": "s1",
                "title": "Senior Backend Engineer",
                "company": "Sample Co",
                "description": "Build Python and PostgreSQL services for payments.",
            }
        ],
        source="synthetic_v1",
        now=datetime.now(UTC),
    )
    emb = HashingEmbedder()
    embed_jobs(db_session, emb)
    scoped = retrieve_jobs(
        db_session,
        query="senior backend engineer python postgresql",
        candidate_id=None,
        filters=JobFilters(sources=["synthetic_v1"]),
        top_k=10,
        embedder=emb,
    )
    titles = {(j.title, j.company) for j in scoped.jobs}
    assert titles == {("Senior Backend Engineer", "Sample Co")}
