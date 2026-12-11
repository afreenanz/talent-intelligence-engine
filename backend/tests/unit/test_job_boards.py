"""Company job-board mapping, against payloads shaped like the real ones (2026-12-11)."""

import json
from pathlib import Path

import httpx
import pytest

from app.integrations.job_boards import common, greenhouse, lever
from app.integrations.job_boards.common import Board, BoardError

FIX = Path(__file__).parents[1] / "fixtures"
GH = Board("greenhouse", "acme", "Acme")
LV = Board("lever", "acme", "Acme")


def client_for(payload: object, status: int = 200) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json=payload))
    )


def test_greenhouse_keeps_india_jobs_and_maps_them() -> None:
    out = greenhouse.fetch(GH, client_for(json.loads((FIX / "greenhouse_board.json").read_text())))
    assert out.total_on_board == 4 and out.outside_india == 1 and out.unusable == 1
    backend, data = out.records
    assert (
        backend["title"] == "Senior Backend Engineer" and backend["company"] == "Acme"
    )  # curated name, not the board's "Acme India"
    assert backend["location"] == "Hybrid in Bangalore, India"
    assert backend["apply_url"] == "https://job-boards.greenhouse.io/acme/jobs/101"
    assert backend["posted_at"] == "2026-12-01T09:00:00-05:00"  # first published, not last edit
    assert "Kubernetes & Docker" in backend["description"] and "<" not in backend["description"]
    assert backend["experience_text"] == "5+ years of strong hands-on experience"
    assert "salary_min" not in backend  # never invented
    assert data["external_id"] == "103"  # remote job counted for India through its Pune office


def test_lever_keeps_india_jobs_and_converts_only_stated_annualisable_pay() -> None:
    out = lever.fetch(LV, client_for(json.loads((FIX / "lever_site.json").read_text())))
    assert out.total_on_board == 3 and out.outside_india == 1
    android, intern = out.records
    assert android["employment_type"] == "full_time" and android["location_type"] == "onsite"
    assert android["salary_min"] == 1_800_000 and android["salary_currency"] == "INR"  # monthly x12
    assert (
        "Jetpack Compose" in android["description"]
        and "What you will need" in android["description"]
    )
    assert android["experience_text"] == "2+ years of experience"
    assert android["posted_at"] == "2025-12-01T08:00:00+00:00"  # createdAt is epoch milliseconds
    assert intern["employment_type"] == "internship" and intern["location_type"] == "hybrid"
    assert "salary_min" not in intern  # hourly pay isn't converted to a yearly figure


@pytest.mark.parametrize("fetch", [greenhouse.fetch, lever.fetch])
def test_unavailable_board_raises(fetch) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(BoardError, match="HTTP 404"):
        fetch(GH, client_for({"error": "not found"}, status=404))


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("Need 3-5 years of relevant experience.", "3-5 years of relevant experience"),
        ("2 to 4 years' experience in Go", "2 to 4 years' experience"),
        (
            "A 20 year old company. Ideal: 4+ years of backend experience",
            "4+ years of backend experience",
        ),
        ("Founded 10 years ago.", None),
    ],
)
def test_experience_text_needs_the_word_experience(text: str, phrase: str | None) -> None:
    assert common.experience_text(text) == phrase


def test_india_filter_and_html_to_text() -> None:
    assert common.is_india("Remote - India") and common.is_india(None, "Gurugram")
    assert not common.is_india("Indianapolis, IN") and not common.is_india(None)
    assert (
        common.html_to_text("<p>A &amp; B</p><ul><li>one</li><li>two</li></ul>")
        == "A & B\none\ntwo"
    )
