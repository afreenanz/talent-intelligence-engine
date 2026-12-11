"""Lever job sites: GET https://api.lever.co/v0/postings/{site}?mode=json

Public, no key for reading (Lever: "all job postings in the published state are publicly
viewable"). Returns every published posting, so a fetch is a full snapshot of that company."""

from datetime import UTC, datetime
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

URL = "https://api.lever.co/v0/postings/{site}"
WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}
COMMITMENT = {
    "full time": "full_time",
    "full-time": "full_time",
    "full time employee": "full_time",
    "part time": "part_time",
    "part-time": "part_time",
    "intern": "internship",
    "internship": "internship",
    "contract": "contract",
    "contractor": "contract",
    "temporary": "temporary",
}
INTERVAL_PER_YEAR = {"per-year-salary": 1, "per-month-salary": 12}


def _description(raw: dict[str, Any]) -> str:
    parts = [str(raw.get("descriptionPlain") or "")]
    for section in raw.get("lists") or []:
        parts.append(str(section.get("text") or ""))
        parts.append(html_to_text(section.get("content")))
    parts.append(str(raw.get("additionalPlain") or ""))
    return "\n".join(" ".join(p.split()) if "\n" not in p else p.strip() for p in parts if p)


def map_job(raw: dict[str, Any], board: Board) -> dict[str, Any] | None:
    title = " ".join(str(raw.get("text") or "").split())
    description = _description(raw)
    if not raw.get("id") or len(title) < 2 or len(description) < 20:
        return None
    cats = raw.get("categories") or {}
    record: dict[str, Any] = {
        "external_id": str(raw["id"]),
        "title": title,
        "company": board.company,
        "description": description,
        "location": cats.get("location") or None,
        "location_type": WORKPLACE.get(str(raw.get("workplaceType") or "").lower()),
        "employment_type": COMMITMENT.get(str(cats.get("commitment") or "").strip().lower()),
        "experience_text": experience_text(description),
        "apply_url": raw.get("hostedUrl") or None,
    }
    created = raw.get("createdAt")
    if isinstance(created, int | float):
        record["posted_at"] = datetime.fromtimestamp(created / 1000, UTC).isoformat()
    salary = raw.get("salaryRange") or {}
    per_year = INTERVAL_PER_YEAR.get(str(salary.get("interval") or ""))
    if per_year and salary.get("currency") and (salary.get("min") or salary.get("max")):
        # The employer's own stated range; anything we can't convert to annual is left out.
        record |= {
            "salary_min": salary["min"] * per_year if salary.get("min") else None,
            "salary_max": salary["max"] * per_year if salary.get("max") else None,
            "salary_currency": str(salary["currency"]).upper(),
            "salary_period": "annual",
        }
    return record


def fetch(board: Board, client: httpx.Client) -> BoardFetch:
    try:
        r = client.get(
            URL.format(site=board.token),
            params={"mode": "json"},
            headers={"User-Agent": USER_AGENT},
        )
    except httpx.HTTPError as exc:
        raise BoardError(f"{board.source}: {type(exc).__name__}") from exc
    if r.status_code != 200:
        raise BoardError(f"{board.source}: HTTP {r.status_code}")
    postings = r.json()
    if not isinstance(postings, list):
        raise BoardError(f"{board.source}: unexpected response")
    out = BoardFetch(board, total_on_board=len(postings))
    for raw in postings:
        cats = raw.get("categories") or {}
        locations = [cats.get("location"), *(cats.get("allLocations") or [])]
        if not (raw.get("country") == "IN" or is_india(*locations)):
            out.outside_india += 1
            continue
        record = map_job(raw, board)
        if record is None:
            out.unusable += 1
        else:
            out.records.append(record)
    return out
