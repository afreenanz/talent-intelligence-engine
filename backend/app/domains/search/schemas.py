import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.db.enums import EmploymentType, LocationType
from app.domains.jobs.schemas import JobSummary

RetrievalMode = Literal["lexical", "dense", "hybrid"]


class JobFilters(BaseModel):
    """Hard filters, applied in SQL *before* ranking in every retriever.

    Unknown values are kept, not excluded: a job that doesn't state a salary isn't removed by a
    salary filter, because most real postings omit it. Only jobs *known* to fail are filtered.
    """

    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=100)
    location_type: LocationType | None = None
    employment_type: EmploymentType | None = None
    min_salary: int | None = Field(default=None, ge=0, description="annual, in salary_currency")
    salary_currency: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    max_experience_required: float | None = Field(
        default=None, ge=0, le=60, description="exclude jobs whose minimum experience is higher"
    )
    company: str | None = Field(default=None, max_length=100)
    listing: Literal["real", "sample"] | None = Field(
        default=None,
        description="real = jobs from company career boards; sample = generated (synthetic) jobs",
    )
    sources: list[str] | None = Field(
        default=None,
        max_length=10,
        description="only jobs from these sources, e.g. ['greenhouse:okta']",
    )


@dataclass(frozen=True)
class RetrievalParams:
    depth: int = 100  # candidates fetched from each retriever before fusion
    rrf_k: int = 60
    lexical_weight: float = 1.0
    dense_weight: float = 1.0


@dataclass
class RetrievedJob:
    job_id: uuid.UUID
    lexical_rank: int | None = None
    semantic_rank: int | None = None
    lexical_score: float | None = None
    similarity: float | None = None
    fused_score: float = 0.0
    title: str = ""
    company: str = ""


@dataclass
class RetrievalResult:
    jobs: list[RetrievedJob]
    mode: RetrievalMode
    lexical_query: str | None
    used_candidate_vector: bool
    timings_ms: dict[str, float] = field(default_factory=dict)
    query_vector: Any = None  # numpy vector used for dense retrieval (reused by the ranker)


# ---------------------------------------------------------------- API


class SearchRequest(BaseModel):
    # A working example for the API docs. Without it, Swagger pre-fills every filter with
    # placeholder values ("city": "string", ...) that silently filter out every job.
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"query": "backend engineer", "top_k": 5}]},
    )

    query: str | None = Field(default=None, max_length=500)
    filters: JobFilters = Field(default_factory=JobFilters)
    top_k: int = Field(default=20, ge=1, le=100)
    mode: RetrievalMode = "hybrid"
    use_profile: bool = Field(
        default=False,
        description="With no query: search with the candidate's profile (recommendation mode)",
    )
    personalize: bool = Field(
        default=True,
        description="Apply your stated and learned preferences (bounded adjustment, ±0.1)",
    )
    ranking: Literal["none", "features", "features+cross_encoder"] = Field(
        default="features",
        description="none = retrieval order; features = weighted ranker; "
        "features+cross_encoder = plus cross-encoder re-ranking of the top 50 (~0.3 s extra)",
    )


class SearchHit(BaseModel):
    job_id: uuid.UUID
    title: str
    company: str
    lexical_rank: int | None
    semantic_rank: int | None
    lexical_score: float | None = None
    similarity: float | None = None
    fused_score: float | None = None
    # Present when ranking != "none"
    score: float | None = None
    stage1_score: float | None = None
    cross_encoder_score: float | None = None
    explanation: list[str] | None = None
    personalization: float | None = None
    role_categories: list[str] | None = None
    exploration: bool | None = None
    features: dict[str, float] | None = None
    contributions: dict[str, float] | None = None
    missing_features: list[str] | None = None
    matched_skills: list[str] | None = Field(default=None, description="Compare only")
    missing_skills: list[str] | None = Field(default=None, description="Compare only")
    job: JobSummary | None = Field(
        default=None,
        description="Display fields (location, salary, work mode) for the card",
    )


class SearchResponse(BaseModel):
    results: list[SearchHit]
    mode: RetrievalMode
    ranking: str = "none"
    weights_version: str | None = None
    search_log_id: uuid.UUID | None = Field(
        default=None, description="Pass back with click/dismiss feedback to attribute it"
    )
    lexical_query: str | None
    used_profile: bool
    timings_ms: dict[str, float]


class BasisJob(BaseModel):
    job_id: uuid.UUID
    title: str
    company: str


class SimilarToSavedResponse(SearchResponse):
    based_on: list[BasisJob] = Field(description="The saved jobs whose average defined 'similar'")


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_ids: list[uuid.UUID] = Field(min_length=2, max_length=5)


class CompareDifference(BaseModel):
    feature: str = Field(description="A ranking feature, or 'preferences' (personalization)")
    points: float = Field(description="Score points this factor adds to the higher job's lead")


class ComparePair(BaseModel):
    higher_job_id: uuid.UUID
    lower_job_id: uuid.UUID
    score_gap: float
    differences: list[CompareDifference]
    summary: str


class CompareResponse(BaseModel):
    jobs: list[SearchHit] = Field(description="Best first, with matched and missing skills")
    pairs: list[ComparePair] = Field(description="Each job against the next one down")
    unknown_job_ids: list[uuid.UUID]
    weights_version: str
