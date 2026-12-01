"""Delete an account and everything that belongs to it.

The database side is one row delete: every table that belongs to a user reaches `users` through
ON DELETE CASCADE (profile, skills, résumés, saved jobs, applications, interactions, search logs,
preferences, conversations and messages, refresh tokens). Two things live outside those tables
and are removed explicitly, after the commit (so a failure there never leaves a half-deleted
account):
- uploaded résumé PDFs on disk;
- the assistant's LangGraph checkpoints, keyed by conversation id in the `langgraph` schema.
"""

import uuid
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import AppError, PermissionDeniedError
from app.domains.agent.checkpointer import get_checkpointer
from app.domains.agent.models import Conversation
from app.domains.auth.models import User
from app.domains.candidates.models import CandidateProfile
from app.domains.resumes.models import Resume

log = structlog.get_logger(__name__)
DEMO_EMAIL = "demo@example.com"  # app.demo imports it from here


class IncorrectPasswordError(AppError):
    # Not 401: the client treats 401 as an expired session and would sign the user out.
    code = "incorrect_password"


def delete_account(session: Session, user: User, password: str) -> None:
    if not security.verify_password(user.password_hash, password):
        raise IncorrectPasswordError("That password is incorrect")
    if user.email == DEMO_EMAIL:
        raise PermissionDeniedError("The shared demo account can't be deleted")

    profile_ids = select(CandidateProfile.id).where(CandidateProfile.user_id == user.id)
    files = list(
        session.scalars(select(Resume.file_path).where(Resume.candidate_id.in_(profile_ids)))
    )
    threads = list(
        session.scalars(select(Conversation.id).where(Conversation.candidate_id.in_(profile_ids)))
    )
    user_id: uuid.UUID = user.id
    session.delete(user)
    session.commit()

    for path in files:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            log.warning("account_file_not_removed", user_id=str(user_id))
    checkpointer = get_checkpointer()
    for thread in threads:
        checkpointer.delete_thread(str(thread))
    log.info("account_deleted", user_id=str(user_id), files=len(files), conversations=len(threads))
