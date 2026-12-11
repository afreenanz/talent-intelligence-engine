"""Refresh real jobs from company job boards: fetch -> the normal ingestion pipeline.

Each board is its own source ("greenhouse:okta") imported as a SNAPSHOT: a board lists every
open job, so a job that disappears from it has closed and is marked removed. One board failing
never touches another board's jobs.

Real listings go through the same validation, normalisation, skill extraction, deduplication
and expiry as the synthetic file. New and changed jobs are embedded afterwards by the caller.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import structlog
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.enums import IngestionMode, JobStatus
from app.domains.ingestion import service as ingestion
from app.domains.ingestion.models import IngestionRun
from app.domains.jobs.models import Job
from app.integrations.job_boards import greenhouse, lever
from app.integrations.job_boards.common import Board, BoardError, BoardFetch

log = structlog.get_logger()
FETCHERS = {"greenhouse": greenhouse.fetch, "lever": lever.fetch}
TIMEOUT_S = 30.0


def load_boards(path: Path) -> list[Board]:
    data = json.loads(path.read_text())
    boards = [Board(b["ats"], b["token"], b["company"]) for b in data["boards"]]
    unknown = {b.ats for b in boards} - set(FETCHERS)
    if unknown:
        raise ValueError(f"unsupported job board types: {sorted(unknown)}")
    return boards


@dataclass
class BoardResult:
    board: Board
    fetched: BoardFetch | None = None
    run: IngestionRun | None = None
    closed: int = 0  # jobs removed because the board no longer lists any India jobs
    error: str | None = None


def _close_all(session: Session, source: str) -> int:
    """The board answered and lists jobs, but none in India: every India job we had is closed.
    (The snapshot importer refuses to remove anything on an empty batch, a guard against broken
    files, so this case is handled explicitly.)"""
    result = session.execute(
        update(Job)
        .where(Job.source == source, Job.status == JobStatus.ACTIVE)
        .values(status=JobStatus.REMOVED, updated_at=datetime.now(UTC))
    )
    session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def refresh_boards(
    session: Session, boards: list[Board], client: httpx.Client | None = None
) -> list[BoardResult]:
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT_S, follow_redirects=True)
    results: list[BoardResult] = []
    try:
        for board in boards:
            result = BoardResult(board)
            results.append(result)
            try:
                result.fetched = FETCHERS[board.ats](board, client)
            except BoardError as exc:  # leave this board's jobs as they were
                result.error = str(exc)
                log.warning("job_board_unavailable", source=board.source, error=str(exc))
                continue
            f = result.fetched
            if f.records:
                result.run = ingestion.ingest(
                    session,
                    f.records,
                    source=board.source,
                    mode=IngestionMode.SNAPSHOT,
                    file_name=f"{board.ats}: {f.total_on_board} on board, {len(f.records)} India",
                )
            elif f.total_on_board > 0:
                result.closed = _close_all(session, board.source)
            log.info(
                "job_board_refreshed",
                source=board.source,
                on_board=f.total_on_board,
                india=len(f.records),
                outside_india=f.outside_india,
                unusable=f.unusable,
                inserted=result.run.inserted if result.run else 0,
                removed=(result.run.removed if result.run else 0) + result.closed,
            )
    finally:
        if own:
            client.close()
    return results
