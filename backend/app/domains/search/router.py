import time
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import NotFoundError
from app.core.rate_limit import SEARCH, by_user
from app.domains.candidates import service as candidates
from app.domains.interactions.service import record_search
from app.domains.jobs.models import Job
from app.domains.jobs.schemas import JobSummary
from app.domains.personalization.adjust import PersonalizationContext
from app.domains.personalization.context import personalization_for
from app.domains.ranking.compare import compare_jobs
from app.domains.ranking.deps import RankerDep, RerankerProviderDep
from app.domains.ranking.service import RankedJob, rank_jobs
from app.domains.search import service, similar
from app.domains.search.deps import EmbedderDep
from app.domains.search.schemas import (
    BasisJob,
    CompareDifference,
    ComparePair,
    CompareRequest,
    CompareResponse,
    JobFilters,
    SearchHit,
    SearchRequest,
    SearchResponse,
    SimilarToSavedResponse,
)
from app.integrations.embeddings.base import Embedder

router = APIRouter(tags=["search"])
RANK_DEPTH = 100  # how many retrieved jobs the ranker sees before cutting to top_k


def _search(
    session: DbSession,
    embedder: Embedder,
    ranker: RankerDep,
    reranker_provider: RerankerProviderDep,
    *,
    log_for: uuid.UUID,
    personalize: bool = True,
    explore_slots: int = 0,
    query: str | None,
    candidate_id: uuid.UUID | None,
    filters: JobFilters,
    top_k: int,
    mode: Literal["lexical", "dense", "hybrid"],
    ranking: str,
) -> SearchResponse:
    """Run a search, then log it with one impression per returned job (positions 1..n)."""
    started = time.perf_counter()
    context = personalization_for(session, log_for) if personalize and ranking != "none" else None
    response = _run_search(
        session,
        embedder,
        ranker,
        reranker_provider,
        query=query,
        candidate_id=candidate_id,
        filters=filters,
        top_k=top_k,
        mode=mode,
        ranking=ranking,
        personalization=context,
        explore_slots=explore_slots,
    )
    log = record_search(
        session,
        log_for,
        query=query,
        filters=filters.model_dump(mode="json", exclude_defaults=True),
        mode=mode,
        ranking=ranking,
        job_ids=[h.job_id for h in response.results],
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    response.search_log_id = log.id
    _attach_summaries(session, response)
    return response


def hits_from_ranking(jobs: list[RankedJob]) -> list[SearchHit]:
    return [
        SearchHit(
            job_id=r.job_id,
            title=r.title,
            company=r.company,
            lexical_rank=r.lexical_rank,
            semantic_rank=r.semantic_rank,
            score=round(r.score, 4),
            stage1_score=round(r.stage1_score, 4),
            cross_encoder_score=None
            if r.cross_encoder_score is None
            else round(r.cross_encoder_score, 3),
            explanation=r.explanation,
            features={k: round(v, 3) for k, v in r.features.items()},
            contributions={k: round(v, 4) for k, v in r.contributions.items()},
            missing_features=r.missing_features,
            personalization=round(r.personalization, 4),
            role_categories=r.role_categories,
            exploration=r.exploration,
        )
        for r in jobs
    ]


def _attach_summaries(session: DbSession, response: SearchResponse) -> None:
    """One batched query for the display fields of every hit (no N+1 from the client)."""
    ids = [h.job_id for h in response.results]
    if not ids:
        return
    jobs = {j.id: j for j in session.scalars(select(Job).where(Job.id.in_(ids)))}
    for hit in response.results:
        job = jobs.get(hit.job_id)
        if job is not None:
            hit.job = JobSummary.model_validate(
                {k: getattr(job, k) for k in JobSummary.model_fields}
            )


def _run_search(
    session: DbSession,
    embedder: Embedder,
    ranker: RankerDep,
    reranker_provider: RerankerProviderDep,
    *,
    query: str | None,
    candidate_id: uuid.UUID | None,
    filters: JobFilters,
    top_k: int,
    mode: Literal["lexical", "dense", "hybrid"],
    ranking: str,
    personalization: PersonalizationContext | None = None,
    explore_slots: int = 0,
) -> SearchResponse:
    retrieved = service.retrieve_jobs(
        session,
        query=query,
        candidate_id=candidate_id,
        filters=filters,
        top_k=top_k if ranking == "none" else RANK_DEPTH,
        embedder=embedder,
        mode=mode,
        # Recommendation mode only: preferred role categories become extra retrieval channels.
        extra_lexical_queries=(
            personalization.preference_queries() if personalization and query is None else None
        ),
    )
    base = {
        "mode": retrieved.mode,
        "lexical_query": retrieved.lexical_query,
        "used_profile": retrieved.used_candidate_vector,
    }
    if ranking == "none":
        hits = [
            SearchHit(
                **{
                    k: getattr(j, k)
                    for k in (
                        "job_id",
                        "title",
                        "company",
                        "lexical_rank",
                        "semantic_rank",
                        "lexical_score",
                        "similarity",
                        "fused_score",
                    )
                }
            )
            for j in retrieved.jobs
        ]
        return SearchResponse(results=hits, timings_ms=retrieved.timings_ms, **base)

    out = rank_jobs(
        session,
        retrieved,
        ranker=ranker,
        candidate_id=candidate_id,
        query=query,
        embedding_model=embedder.spec.name,
        stage=ranking,  # type: ignore[arg-type]
        reranker=reranker_provider() if ranking == "features+cross_encoder" else None,
        top_k=top_k,
        personalization=personalization,
        explore_slots=explore_slots,
    )
    hits = hits_from_ranking(out.jobs)
    return SearchResponse(
        results=hits,
        ranking=ranking,
        weights_version=out.weights_version,
        timings_ms={**retrieved.timings_ms, **out.timings_ms},
        **base,
    )


@router.post("/jobs/search", response_model=SearchResponse, dependencies=[Depends(by_user(SEARCH))])
def search_jobs(
    body: SearchRequest,
    user: CurrentUser,
    session: DbSession,
    embedder: EmbedderDep,
    ranker: RankerDep,
    reranker_provider: RerankerProviderDep,
) -> SearchResponse:
    """Retrieve (lexical / dense / hybrid), then rank. When you search with a query, your profile
    (if filled in) still feeds the ranking features: skills, experience, salary, location."""
    profile = candidates.get_my_profile(session, user.id)
    return _search(
        session,
        embedder,
        ranker,
        reranker_provider,
        query=body.query,
        candidate_id=profile.id if (body.use_profile or body.query) else None,
        filters=body.filters,
        top_k=body.top_k,
        mode=body.mode,
        ranking=body.ranking,
        log_for=profile.id,
        personalize=body.personalize,
    )


@router.get(
    "/recommendations",
    response_model=SearchResponse,
    tags=["recommendations"],
    dependencies=[Depends(by_user(SEARCH))],
)
def recommendations(
    user: CurrentUser,
    session: DbSession,
    embedder: EmbedderDep,
    ranker: RankerDep,
    reranker_provider: RerankerProviderDep,
    top_k: Annotated[int, Query(ge=1, le=50)] = 20,
    ranking: Annotated[Literal["features", "features+cross_encoder"], Query()] = "features",
    personalize: bool = True,
) -> SearchResponse:
    """Jobs for you, from your profile alone. Personalisation from your activity is Milestone 5."""
    profile = candidates.get_my_profile(session, user.id)
    return _search(
        session,
        embedder,
        ranker,
        reranker_provider,
        query=None,
        candidate_id=profile.id,
        filters=JobFilters(),
        top_k=top_k,
        mode="hybrid",
        ranking=ranking,
        log_for=profile.id,
        personalize=personalize,
        # 2 exploration slots per 20 recommendations (none in short lists)
        explore_slots=2 if personalize and top_k >= 10 else 0,
    )


@router.get(
    "/jobs/similar-to-saved",
    response_model=SimilarToSavedResponse,
    dependencies=[Depends(by_user(SEARCH))],
)
def similar_to_saved(
    user: CurrentUser,
    session: DbSession,
    embedder: EmbedderDep,
    ranker: RankerDep,
    top_k: Annotated[int, Query(ge=1, le=50)] = 10,
) -> SimilarToSavedResponse:
    """Jobs like the ones you saved (the average of their embeddings), ranked for you. Saved
    jobs themselves are excluded."""
    started = time.perf_counter()
    profile = candidates.get_my_profile(session, user.id)
    retrieved, basis = similar.similar_to_saved(session, profile.id, embedder, depth=RANK_DEPTH)
    out = rank_jobs(
        session,
        retrieved,
        ranker=ranker,
        candidate_id=profile.id,
        query=None,
        embedding_model=embedder.spec.name,
        top_k=top_k,
        personalization=personalization_for(session, profile.id),
    )
    response = SimilarToSavedResponse(
        results=hits_from_ranking(out.jobs),
        mode=retrieved.mode,
        ranking="features",
        weights_version=out.weights_version,
        lexical_query=None,
        used_profile=False,
        timings_ms={**retrieved.timings_ms, **out.timings_ms},
        based_on=[BasisJob(job_id=i, title=t, company=c) for i, t, c in basis],
    )
    log = record_search(
        session,
        profile.id,
        query=None,
        filters={},
        mode="similar_to_saved",
        ranking="features",
        job_ids=[h.job_id for h in response.results],
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    response.search_log_id = log.id
    _attach_summaries(session, response)
    return response


@router.post(
    "/jobs/compare", response_model=CompareResponse, dependencies=[Depends(by_user(SEARCH))]
)
def compare(
    body: CompareRequest,
    user: CurrentUser,
    session: DbSession,
    embedder: EmbedderDep,
    ranker: RankerDep,
) -> CompareResponse:
    """Rank 2-5 jobs you chose and show, for each neighbouring pair, which factors make the
    higher one score higher. The listed differences come from the ranker's own contributions."""
    profile = candidates.get_my_profile(session, user.id)
    result = compare_jobs(
        session,
        body.job_ids,
        ranker=ranker,
        candidate_id=profile.id,
        embedder=embedder,
        personalization=personalization_for(session, profile.id),
    )
    if len(result.jobs) < 2:
        raise NotFoundError("At least two of these jobs must exist to compare them")
    hits = SearchResponse(
        results=hits_from_ranking(result.jobs),
        mode="hybrid",
        lexical_query=None,
        used_profile=False,
        timings_ms={},
    )
    _attach_summaries(session, hits)
    by_id = {r.job_id: r for r in result.jobs}
    for hit in hits.results:
        hit.matched_skills = by_id[hit.job_id].matched_skills
        hit.missing_skills = by_id[hit.job_id].missing_skills
    return CompareResponse(
        jobs=hits.results,
        pairs=[
            ComparePair(
                higher_job_id=pg.higher.job_id,
                lower_job_id=pg.lower.job_id,
                score_gap=pg.score_gap,
                differences=[
                    CompareDifference(feature=d.feature, points=d.points) for d in pg.differences
                ],
                summary=pg.sentence(),
            )
            for pg in result.pairs
        ],
        unknown_job_ids=result.unknown_job_ids,
        weights_version=ranker.version,
    )
