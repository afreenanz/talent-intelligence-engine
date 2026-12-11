"""Greenhouse job boards: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true

Public, no key (only submitting applications needs auth). One request returns every open job on
the board, so a fetch is a full snapshot of that company's openings."""

from typing import Any

import httpx

from app.integrations.job_boards.common import (
    USER_AGENT,
    Board,
    BoardError,
    BoardFetch,
    experience_text,
    html_to_text,
    is_india,
)

URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


def map_job(raw: dict[str, Any], board: Board) -> dict[str, Any] | None:
    title = " ".join(str(raw.get("title") or "").split())
    description = html_to_text(raw.get("content"), escaped=True)
    if not raw.get("id") or len(title) < 2 or len(description) < 20:
        return None
    location = (raw.get("location") or {}).get("name") or None
    return {
        "external_id": str(raw["id"]),
        "title": title,
        # The curated name from data/job_boards (Greenhouse's company_name varies: "HackerRank
        # Careers", regional entities), so one company reads the same everywhere.
        "company": board.company,
        "description": description,
        "location": location,
        "experience_text": experience_text(description),
        "posted_at": raw.get("first_published") or raw.get("updated_at"),
        "apply_url": raw.get("absolute_url") or None,
    }


def fetch(board: Board, client: httpx.Client) -> BoardFetch:
    try:
        r = client.get(
            URL.format(token=board.token),
            params={"content": "true"},
            headers={"User-Agent": USER_AGENT},
        )
    except httpx.HTTPError as exc:
        raise BoardError(f"{board.source}: {type(exc).__name__}") from exc
    if r.status_code != 200:
        raise BoardError(f"{board.source}: HTTP {r.status_code}")
    jobs = r.json().get("jobs") or []
    out = BoardFetch(board, total_on_board=len(jobs))
    for raw in jobs:
        location = (raw.get("location") or {}).get("name")
        offices = [o.get("name") for o in raw.get("offices") or []]
        if not is_india(location, *offices):
            out.outside_india += 1
            continue
        record = map_job(raw, board)
        if record is None:
            out.unusable += 1
        else:
            out.records.append(record)
    return out
