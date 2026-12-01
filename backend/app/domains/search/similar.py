"""Jobs similar to the ones a candidate saved.

Method: average the embeddings of the candidate's most recent saved jobs (a centroid), then run
the normal dense retriever with that vector, excluding the saved jobs. The ranker then scores the
results as usual, with semantic similarity measured against the same centroid, so "similar" and
"fits your profile" both count.

Why a centroid: one vector, one query, deterministic, and it reuses the existing retriever.
Limitation: if someone saves very different jobs (say, backend and design), the average sits
between them and can match neither well. Per-job neighbours with fusion would handle that,
at one query per saved job.
"""

import uuid

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.interactions.models import SavedJob
from app.domains.jobs.models import Job
from app.domains.search import retrievers
from app.domains.search.models import JobEmbedding
from app.domains.search.schemas import JobFilters, RetrievalResult, RetrievedJob
from app.domains.search.service import EmptySearchError
from app.integrations.embeddings.base import Embedder, Vector

MAX_SAVED = 20  # most recent saved jobs that define the centroid


def saved_basis(session: Session, candidate_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(SavedJob.job_id)
            .where(SavedJob.candidate_id == candidate_id)
            .order_by(SavedJob.created_at.desc(), SavedJob.job_id)
            .limit(MAX_SAVED)
        )
    )


def similar_to_saved(
    session: Session, candidate_id: uuid.UUID, embedder: Embedder, depth: int = 100
) -> tuple[RetrievalResult, list[tuple[uuid.UUID, str, str]]]:
    """Returns the retrieval result and the saved jobs it was based on (id, title, company)."""
    basis = saved_basis(session, candidate_id)
    if not basis:
        raise EmptySearchError("You have no saved jobs yet. Save a few, then try again.")
    model = embedder.spec.name
    vectors = session.scalars(
        select(JobEmbedding.embedding).where(
            JobEmbedding.job_id.in_(basis), JobEmbedding.embedding_model == model
        )
    ).all()
    if not vectors:
        raise EmptySearchError("Your saved jobs aren't indexed yet. Try again shortly.")
    mean = np.asarray(vectors, dtype=np.float32).mean(axis=0)
    norm = float(np.linalg.norm(mean))
    if norm == 0.0:
        raise EmptySearchError("Your saved jobs can't be compared. Try saving a few more.")
    centroid: Vector = (mean / norm).astype(np.float32)

    exclude = set(basis)
    hits = [
        (jid, sim)
        for jid, sim in retrievers.dense_search(
            session, centroid, model, JobFilters(), depth + len(basis)
        )
        if jid not in exclude
    ][:depth]
    jobs = [
        RetrievedJob(job_id=jid, semantic_rank=rank, similarity=sim, fused_score=sim)
        for rank, (jid, sim) in enumerate(hits, start=1)
    ]
    names = {
        row.id: (row.title, row.company)
        for row in session.execute(select(Job.id, Job.title, Job.company).where(Job.id.in_(basis)))
    }
    based_on = [(i, *names[i]) for i in basis if i in names]
    result = RetrievalResult(
        jobs=jobs,
        mode="dense",
        lexical_query=None,
        used_candidate_vector=False,
        query_vector=centroid,
    )
    return result, based_on
