from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_session_factory
from app.models.orm import SearchJob, User
from app.models.schemas import SearchRequest, SearchResponse
from app.providers.http import ProviderError
from app.services.discovery import LiveProvidersUnavailable, run_search
from app.services.history import record_search

logger = logging.getLogger(__name__)

# Jobs are polling/streaming state, not history: keep them for a day, then prune on next start.
JOB_TTL_SECONDS = 24 * 3600
ACTIVE_STATUSES = ("queued", "running")
HEARTBEAT_SECONDS = 15.0
STREAM_POLL_SECONDS = 0.25
# Keep the in-memory event log briefly after the end, so a reconnecting tab can replay it.
CHANNEL_RETENTION_SECONDS = 600


class SearchJobNotFound(LookupError):
    """The job does not exist or belongs to another user."""


@dataclass
class JobChannel:
    """In-process progress log for one job.

    The list is kept so a reloading browser can replay what already happened. Progress is
    best-effort: a restart loses the stream, never the run or its history row.
    """

    events: list[dict[str, Any]] = field(default_factory=list)
    status: str = "queued"
    task: asyncio.Task | None = None


_CHANNELS: dict[str, JobChannel] = {}


def _now() -> int:
    return int(time.time())


def _session():
    return get_session_factory()()


def channel(job_id: str) -> JobChannel | None:
    return _CHANNELS.get(job_id)


def owned_job(session: Session, user: User, job_id: str) -> SearchJob:
    job = session.get(SearchJob, job_id)
    # A foreign job is reported as missing, never as forbidden: no existence leak.
    if job is None or job.user_id != user.id:
        raise SearchJobNotFound(job_id)
    return job


def _emit(job_id: str, event: dict[str, Any]) -> None:
    """Publish an event to the live stream and persist the latest state."""
    job_channel = _CHANNELS.get(job_id)
    if job_channel is not None:
        job_channel.events.append(event)
        job_channel.status = (
            "done"
            if event["type"] == "done"
            else "failed"
            if event["type"] == "error"
            else "running"
        )
    with _session() as session:
        job = session.get(SearchJob, job_id)
        if job is None:
            return
        job.updated_at = _now()
        if event["type"] == "done":
            job.status = "done"
            job.response_json = json.dumps(event["result"])
            job.error = None
        elif event["type"] == "error":
            job.status = "failed"
            job.error = event["message"]
        else:
            job.status = "running"
            job.progress_json = json.dumps(event)
        session.commit()
    if event["type"] in ("done", "error"):
        # The DB row keeps the result; the in-memory log only serves reconnecting tabs.
        asyncio.get_running_loop().call_later(
            CHANNEL_RETENTION_SECONDS, _CHANNELS.pop, job_id, None
        )


def _prune(session: Session, user_id: int) -> None:
    session.execute(
        delete(SearchJob).where(
            SearchJob.user_id == user_id,
            SearchJob.created_at < _now() - JOB_TTL_SECONDS,
        )
    )


def start_job(
    session: Session,
    user: User,
    request: SearchRequest,
    settings: Settings,
) -> SearchJob:
    """Create the job, return immediately, run the paid work on the event loop."""
    active = session.scalar(
        select(SearchJob)
        .where(SearchJob.user_id == user.id, SearchJob.status.in_(ACTIVE_STATUSES))
        .order_by(SearchJob.created_at.desc())
    )
    if active is not None:
        # Double-click safety: never start a second paid run for the same user.
        return active

    _prune(session, user.id)
    job = SearchJob(
        id=uuid.uuid4().hex,
        user_id=user.id,
        status="queued",
        created_at=_now(),
        updated_at=_now(),
        request_json=request.model_dump_json(),
        progress_json="{}",
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    _CHANNELS[job.id] = JobChannel(
        task=asyncio.create_task(_run(job.id, request, user.id, settings))
    )
    return job


async def _run(
    job_id: str,
    request: SearchRequest,
    user_id: int,
    settings: Settings,
) -> None:
    started = time.monotonic()

    def report(*, stage: str, message: str, **fields: Any) -> None:
        try:
            _emit(
                job_id,
                {
                    "type": "progress",
                    "stage": stage,
                    "message": message,
                    "elapsed_s": round(time.monotonic() - started, 1),
                    **fields,
                },
            )
        except SQLAlchemyError:
            # Progress is a nicety; losing it must not kill a paid run.
            logger.warning("Could not persist progress for search job %s", job_id, exc_info=True)

    try:
        response = await run_search(request, settings, progress=report)
    except LiveProvidersUnavailable as exc:
        _fail(job_id, str(exc))
        return
    except ProviderError as exc:
        _fail(job_id, f"Provider error: {exc}")
        return
    except Exception:
        logger.exception("Search job %s failed", job_id)
        _fail(
            job_id,
            "The search failed unexpectedly. Check the server log; any provider calls it "
            "made are already counted.",
        )
        return

    try:
        _save_history(user_id, request, response, settings)
        _emit(job_id, {"type": "done", "result": response.model_dump(mode="json")})
    except Exception:
        # The run itself succeeded: never lose it because the job row could not be written.
        logger.exception("Could not finalise search job %s", job_id)


def _fail(job_id: str, message: str) -> None:
    try:
        _emit(job_id, {"type": "error", "message": message})
    except SQLAlchemyError:
        logger.exception("Could not record the failure of search job %s", job_id)


def _save_history(
    user_id: int, request: SearchRequest, response: SearchResponse, settings: Settings
) -> None:
    # A history write failure must not throw away a paid, successful search.
    with _session() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        try:
            record_search(session, user, request, response, settings)
        except SQLAlchemyError:
            logger.exception("Could not save search history for user %s", user_id)
            session.rollback()


def mark_interrupted_jobs() -> None:
    """A run cannot survive a restart: say so instead of showing 'running' forever."""
    with _session() as session:
        session.execute(
            update(SearchJob)
            .where(SearchJob.status.in_(ACTIVE_STATUSES))
            .values(
                status="failed",
                error="The server restarted before this run finished. Start the search again.",
                updated_at=_now(),
            )
        )
        session.commit()


def job_state(job: SearchJob) -> dict[str, Any]:
    progress = None
    try:
        progress = json.loads(job.progress_json) if job.progress_json else None
    except json.JSONDecodeError:
        progress = None
    return {
        "id": job.id,
        "status": job.status,
        "progress": progress,
        "error": job.error,
        "result": json.loads(job.response_json) if job.response_json else None,
    }


def _format(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


def _persisted_fallback(job_id: str) -> list[dict[str, Any]]:
    with _session() as session:
        job = session.get(SearchJob, job_id)
        if job is None:
            return [{"type": "error", "message": "This search is no longer available."}]
        if job.status == "done" and job.response_json:
            return [{"type": "done", "result": json.loads(job.response_json)}]
        if job.status == "failed":
            return [
                {
                    "type": "error",
                    "message": job.error or "The search failed. Start it again.",
                }
            ]
        return [
            {
                "type": "error",
                "message": "This run is not streaming in this server process. Reload History in "
                "a moment; it is saved as soon as it finishes.",
            }
        ]


async def event_stream(job_id: str) -> AsyncIterator[str]:
    job_channel = _CHANNELS.get(job_id)
    if job_channel is None:
        for event in _persisted_fallback(job_id):
            yield _format(event)
        return

    sent = 0
    last_chunk = time.monotonic()
    while True:
        while sent < len(job_channel.events):
            yield _format(job_channel.events[sent])
            sent += 1
            last_chunk = time.monotonic()
        if job_channel.status in ("done", "failed") and sent >= len(job_channel.events):
            return
        if time.monotonic() - last_chunk >= HEARTBEAT_SECONDS:
            # Keeps proxies (and the Next rewrite) from treating the stream as idle.
            yield ": keepalive\n\n"
            last_chunk = time.monotonic()
        await asyncio.sleep(STREAM_POLL_SECONDS)
