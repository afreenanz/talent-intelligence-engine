"""Pair gaps: the listed differences come from the ranker's own contributions."""

import uuid

from app.domains.ranking.compare import MIN_POINTS, PREFERENCES, pair_gap
from app.domains.ranking.service import RankedJob


def job(title: str, contributions: dict[str, float], personalization: float = 0.0) -> RankedJob:
    s = sum(contributions.values())
    return RankedJob(
        job_id=uuid.uuid4(),
        title=title,
        company="Co",
        score=s + personalization,
        stage1_score=s,
        cross_encoder_score=None,
        features={},
        contributions=contributions,
        missing_features=[],
        explanation=[],
        lexical_rank=None,
        semantic_rank=None,
        personalization=personalization,
    )


def test_differences_add_up_to_the_score_gap_and_are_sorted() -> None:
    a = job("A", {"skills": 0.30, "salary": 0.10, "location": 0.05}, personalization=0.02)
    b = job("B", {"skills": 0.10, "salary": 0.15, "location": 0.05})
    gap = pair_gap(a, b)
    assert gap.score_gap == round(a.score - b.score, 4) == 0.17
    assert [(d.feature, d.points) for d in gap.differences] == [
        ("skills", 0.2),
        ("salary", -0.05),
        (PREFERENCES, 0.02),
    ]
    assert round(sum(d.points for d in gap.differences), 4) == gap.score_gap  # nothing hidden here
    assert "ranks above B at Co by 0.17" in gap.sentence() and "salary (-0.05)" in gap.sentence()


def test_tiny_and_equal_factors_are_left_out() -> None:
    a = job("A", {"skills": 0.2, "recency": 0.1 + MIN_POINTS / 2})
    b = job("B", {"skills": 0.2, "recency": 0.1})
    gap = pair_gap(a, b)
    assert gap.differences == []
    assert "almost the same" in gap.sentence()


def test_at_most_three_differences() -> None:
    a = job("A", {f"f{i}": 0.1 for i in range(6)})
    b = job("B", {f"f{i}": 0.0 for i in range(6)})
    assert len(pair_gap(a, b).differences) == 3
