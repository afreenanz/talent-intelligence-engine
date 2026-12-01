"""DELETE /auth/me removes the account, its rows (cascade), its files and its agent checkpoints."""

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.agent.checkpointer import get_checkpointer
from app.domains.agent.models import Conversation, Message
from app.domains.agent.router import llm_dependency
from app.domains.auth.models import RefreshToken, User
from app.domains.candidates.models import CandidateProfile
from app.domains.preferences.models import AgentMemory
from app.domains.resumes.models import Resume
from app.domains.resumes.router import get_resume_processor
from app.domains.search.deps import embedder_dependency
from app.main import app
from tests.conftest import auth_header, register_and_login
from tests.fakes import HashingEmbedder, ScriptedToolLLM, text_turn
from tests.pdf_factory import SAMPLE_RESUME_LINES, make_pdf

pytestmark = pytest.mark.usefixtures("taxonomy")
ME = "/api/v1/auth/me"
PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def stubs() -> Iterator[None]:
    app.dependency_overrides[get_resume_processor] = lambda: lambda rid: None  # store only
    app.dependency_overrides[embedder_dependency] = lambda: HashingEmbedder()
    app.dependency_overrides[llm_dependency] = lambda: ScriptedToolLLM(text_turn("Hello."))
    yield
    for dep in (get_resume_processor, embedder_dependency, llm_dependency):
        app.dependency_overrides.pop(dep, None)


def count(db: Session, model: type, **where: object) -> int:
    stmt = select(func.count()).select_from(model)
    for k, v in where.items():
        stmt = stmt.where(getattr(model, k) == v)
    return db.scalar(stmt) or 0


def test_delete_account_removes_everything(client: TestClient, db_session: Session) -> None:
    h = auth_header(register_and_login(client))
    other = auth_header(register_and_login(client, email="bob@example.com"))
    r = client.post(
        "/api/v1/candidates/resume",
        files={"file": ("cv.pdf", make_pdf(SAMPLE_RESUME_LINES), "application/pdf")},
        headers=h,
    )
    assert r.status_code == 202, r.text
    client.put(
        "/api/v1/candidates/me/preferences/location_type",
        json={"value": {"value": "remote"}},
        headers=h,
    )
    conv = client.post("/api/v1/agent/chat", json={"message": "hi"}, headers=h).json()[
        "conversation_id"
    ]
    client.post("/api/v1/agent/chat", json={"message": "hi"}, headers=other)

    user_id = db_session.scalars(select(User.id).where(User.email == "alice@example.com")).one()
    profile_id = db_session.scalars(
        select(CandidateProfile.id).where(CandidateProfile.user_id == user_id)
    ).one()
    pdf = Path(db_session.scalars(select(Resume.file_path)).one())
    assert pdf.exists()
    config = {"configurable": {"thread_id": conv}}
    assert get_checkpointer().get_tuple(config) is not None  # type: ignore[arg-type]

    wrong = client.request("DELETE", ME, json={"password": "not-my-password"}, headers=h)
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "incorrect_password"
    assert count(db_session, User, id=user_id) == 1  # nothing happened

    assert client.request("DELETE", ME, json={"password": PASSWORD}, headers=h).status_code == 204
    db_session.expire_all()
    assert count(db_session, User, id=user_id) == 0
    assert count(db_session, CandidateProfile, id=profile_id) == 0
    assert count(db_session, RefreshToken, user_id=user_id) == 0
    assert count(db_session, AgentMemory, candidate_id=profile_id) == 0
    assert count(db_session, Resume, candidate_id=profile_id) == 0
    assert count(db_session, Conversation, id=uuid.UUID(conv)) == 0
    assert not pdf.exists()
    assert get_checkpointer().get_tuple(config) is None  # type: ignore[arg-type]

    # The account is gone: its token no longer works and it can't sign in.
    assert client.get(ME, headers=h).status_code == 401
    login = client.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": PASSWORD}
    )
    assert login.status_code == 401
    # Someone else's data is untouched.
    assert client.get("/api/v1/agent/conversations", headers=other).json()
    assert count(db_session, Message) > 0


def test_delete_needs_auth_and_a_password(client: TestClient) -> None:
    assert client.request("DELETE", ME, json={"password": PASSWORD}).status_code == 401
    h = auth_header(register_and_login(client))
    assert client.request("DELETE", ME, json={}, headers=h).status_code == 422


def test_shared_demo_account_cannot_be_deleted(client: TestClient) -> None:
    h = auth_header(register_and_login(client, email="demo@example.com"))
    r = client.request("DELETE", ME, json={"password": PASSWORD}, headers=h)
    assert r.status_code == 403
    assert client.get(ME, headers=h).status_code == 200
