"""POST /jobs/compare and GET /jobs/similar-to-saved against a real database."""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.ingestion import service as ingestion
from app.domains.jobs.models import Job
from app.domains.search.deps import embedder_dependency
from app.domains.search.indexing import embed_jobs
from app.main import app
from tests.conftest import auth_header, register_and_login
from tests.fakes import HashingEmbedder

pytestmark = pytest.mark.usefixtures("taxonomy")
MISSING = "00000000-0000-4000-8000-000000000000"


@pytest.fixture(autouse=True)
def jobs(db_session: Session) -> Iterator[dict[str, str]]:
    def rec(eid: str, title: str, desc: str, skills: list[str]) -> dict[str, object]:
        return {
            "external_id": eid,
            "title": title,
            "company": f"{title} Co",
            "description": desc,
            "location": "Pune",
            "required_skills": skills,
        }

    ingestion.ingest(
        db_session,
        [
            rec(
                "py",
                "Python Backend Engineer",
                "Python APIs with PostgreSQL.",
                ["Python", "PostgreSQL"],
            ),
            rec(
                "py2", "Backend Developer", "Python services and PostgreSQL databases.", ["Python"]
            ),
            rec("java", "Java Developer", "Java services with Spring.", ["Java"]),
            rec("ui", "Frontend Designer", "React interfaces and visual design.", ["React"]),
        ],
        source="cmp",
        now=datetime.now(UTC),
    )
    emb = HashingEmbedder()
    embed_jobs(db_session, emb)
    app.dependency_overrides[embedder_dependency] = lambda: emb
    yield {
        j.external_id: str(j.id) for j in db_session.scalars(select(Job).where(Job.source == "cmp"))
    }
    app.dependency_overrides.pop(embedder_dependency, None)


def python_user(client: TestClient) -> dict[str, str]:
    h = auth_header(register_and_login(client))
    client.put(
        "/api/v1/candidates/me",
        json={"skills": [{"name": "Python"}, {"name": "PostgreSQL"}], "profile_summary": "Backend"},
        headers=h,
    )
    return h


def test_compare_ranks_jobs_and_explains_the_gap(client: TestClient, jobs: dict[str, str]) -> None:
    h = python_user(client)
    r = client.post("/api/v1/jobs/compare", json={"job_ids": [jobs["java"], jobs["py"]]}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [j["job_id"] for j in body["jobs"]] == [jobs["py"], jobs["java"]]  # best first
    py, java = body["jobs"]
    assert py["matched_skills"] == ["PostgreSQL", "Python"] and py["missing_skills"] == []
    assert java["matched_skills"] == [] and java["missing_skills"] == ["Java"]
    (pair,) = body["pairs"]
    assert pair["higher_job_id"] == jobs["py"] and pair["score_gap"] > 0
    assert pair["differences"][0]["feature"] == "required_skill_coverage"
    assert pair["differences"][0]["points"] > 0
    assert pair["summary"].startswith(
        "Python Backend Engineer at Python Backend Engineer Co ranks above"
    )
    assert py["job"]["id"] == jobs["py"]  # display fields attached


def test_compare_validation_unknown_ids_and_auth(client: TestClient, jobs: dict[str, str]) -> None:
    assert (
        client.post(
            "/api/v1/jobs/compare", json={"job_ids": [jobs["py"], jobs["java"]]}
        ).status_code
        == 401
    )
    h = python_user(client)
    one = client.post("/api/v1/jobs/compare", json={"job_ids": [jobs["py"]]}, headers=h)
    assert one.status_code == 422
    six = client.post("/api/v1/jobs/compare", json={"job_ids": [jobs["py"]] * 6}, headers=h)
    assert six.status_code == 422
    r = client.post(
        "/api/v1/jobs/compare", json={"job_ids": [jobs["py"], jobs["java"], MISSING]}, headers=h
    )
    assert r.status_code == 200 and r.json()["unknown_job_ids"] == [MISSING]
    lone = client.post("/api/v1/jobs/compare", json={"job_ids": [jobs["py"], MISSING]}, headers=h)
    assert lone.status_code == 404
    dup = client.post("/api/v1/jobs/compare", json={"job_ids": [jobs["py"], jobs["py"]]}, headers=h)
    assert dup.status_code == 404  # one distinct job can't be compared


def test_similar_to_saved_excludes_saved_and_names_its_basis(
    client: TestClient, jobs: dict[str, str]
) -> None:
    h = python_user(client)
    empty = client.get("/api/v1/jobs/similar-to-saved", headers=h)
    assert empty.status_code == 400 and empty.json()["error"]["code"] == "empty_search"
    client.post("/api/v1/saved-jobs", json={"job_id": jobs["py"]}, headers=h)
    r = client.get("/api/v1/jobs/similar-to-saved", params={"top_k": 3}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [b["job_id"] for b in body["based_on"]] == [jobs["py"]]
    ids = [hit["job_id"] for hit in body["results"]]
    assert jobs["py"] not in ids and len(ids) == 3
    assert ids[0] == jobs["py2"]  # the other Python/PostgreSQL job is the closest
    assert body["search_log_id"] and body["results"][0]["job"]["id"] == ids[0]


def test_similar_to_saved_is_per_user(client: TestClient, jobs: dict[str, str]) -> None:
    a = python_user(client)
    client.post("/api/v1/saved-jobs", json={"job_id": jobs["py"]}, headers=a)
    b = auth_header(register_and_login(client, email="other@example.com"))
    assert client.get("/api/v1/jobs/similar-to-saved", headers=b).status_code == 400


def test_agent_tools_apply_skills_to_use_like_search_does(
    client: TestClient, db_session: Session
) -> None:
    """Regression: the agent built its own personalization and skipped `skills_to_use`."""
    from app.domains.agent import tools as agent_tools
    from app.domains.candidates.models import CandidateProfile
    from app.domains.ranking.weighted import WeightedRanker

    h = python_user(client)
    r = client.put(
        "/api/v1/candidates/me/preferences/skills_to_use",
        json={"value": {"skills": ["Java"]}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    profile = db_session.scalars(select(CandidateProfile)).one()
    ctx = agent_tools.ToolContext(
        session=db_session,
        user_id=profile.user_id,
        candidate_id=profile.id,
        embedder=HashingEmbedder(),
        ranker=WeightedRanker.from_file(),
    )
    assert agent_tools._personalization(ctx).extra_skill_ids  # Java resolved to a skill id
