"""Compare specific jobs for one candidate, using the same ranker as search.

Nothing here is estimated: each job's score is the ranker's score, and each difference is the gap
between two jobs' weighted feature contributions (w_i * f_i), plus the personalization
adjustment. Because score = sum of contributions + personalization, the listed differences add
up exactly to the score gap, so "why is A above B" has a precise answer.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.domains.personalization.adjust import PersonalizationContext
from app.domains.ranking.service import RankedJob, rank_specific_jobs
from app.domains.ranking.weighted import WeightedRanker
from app.integrations.embeddings.base import Embedder

MAX_COMPARE = 5
PREFERENCES = "preferences"  # pseudo-feature: the personalization adjustment
TOP_DIFFERENCES = 3
MIN_POINTS = 0.005  # smaller gaps are noise in a two-decimal score


@dataclass
class Difference:
    feature: str
    points: float  # how much this feature adds to the higher job's lead (negative = favours lower)


@dataclass
class PairGap:
    higher: RankedJob
    lower: RankedJob
    score_gap: float
    differences: list[Difference]  # largest |points| first, at most TOP_DIFFERENCES

    def sentence(self) -> str:
        head = (
            f"{self.higher.title} at {self.higher.company} ranks above {self.lower.title} at "
            f"{self.lower.company} by {self.score_gap:.2f}"
        )
        if not self.differences:
            return head + "; they score almost the same on every factor."
        parts = [
            f"{d.feature.replace('_', ' ')} ({'+' if d.points > 0 else '-'}{abs(d.points):.2f})"
            for d in self.differences
        ]
        return head + ". Biggest differences: " + ", ".join(parts) + "."


@dataclass
class Comparison:
    jobs: list[RankedJob]  # best first
    unknown_job_ids: list[uuid.UUID]
    pairs: list[PairGap]  # each job against the next one down


def pair_gap(higher: RankedJob, lower: RankedJob) -> PairGap:
    raw = {
        k: higher.contributions[k] - lower.contributions.get(k, 0.0) for k in higher.contributions
    }
    raw[PREFERENCES] = higher.personalization - lower.personalization
    diffs = sorted(
        (Difference(k, round(v, 4)) for k, v in raw.items() if abs(v) >= MIN_POINTS),
        key=lambda d: -abs(d.points),
    )
    return PairGap(higher, lower, round(higher.score - lower.score, 4), diffs[:TOP_DIFFERENCES])


def compare_jobs(
    session: Session,
    job_ids: list[uuid.UUID],
    *,
    ranker: WeightedRanker,
    candidate_id: uuid.UUID,
    embedder: Embedder,
    personalization: PersonalizationContext | None,
) -> Comparison:
    out, unknown = rank_specific_jobs(
        session,
        job_ids,
        ranker=ranker,
        candidate_id=candidate_id,
        embedder=embedder,
        personalization=personalization,
    )
    pairs = [pair_gap(a, b) for a, b in zip(out.jobs, out.jobs[1:], strict=False)]
    return Comparison(out.jobs, unknown, pairs)
