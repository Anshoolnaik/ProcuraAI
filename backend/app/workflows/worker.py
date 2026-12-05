"""Background execution of workflow runs.

Runs are queued in the database (status 'queued'). The worker claims one at a time with
SELECT ... FOR UPDATE SKIP LOCKED, so several workers (threads or processes) never pick the same
run. Queueing in the database rather than in memory means nothing is lost when the API restarts:
on startup, runs left 'running' by a crashed process are re-queued and resume from their last
completed stage.

Started by the API (app.main lifespan) unless WORKFLOW_WORKER_ENABLED=false. Tests call
`drain()` to execute queued runs synchronously.
"""
import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.models.workflow import WorkflowRun
from app.workflows.engine import execute_run

log = logging.getLogger("procura.workflow")
STALE_AFTER = timedelta(minutes=10)


def claim_next() -> uuid.UUID | None:
    with SessionLocal() as db:
        run_id = db.scalar(
            select(WorkflowRun.id).where(WorkflowRun.status == "queued")
            .order_by(WorkflowRun.queued_at).limit(1).with_for_update(skip_locked=True)
        )
        if run_id is None:
            return None
        db.execute(update(WorkflowRun).where(WorkflowRun.id == run_id).values(
            status="running", heartbeat_at=datetime.now(UTC)))
        db.commit()
        return run_id


def requeue_stale(older_than: timedelta = STALE_AFTER) -> int:
    """Runs whose worker died mid-stage go back to the queue; they resume where they stopped."""
    cutoff = datetime.now(UTC) - older_than
    with SessionLocal() as db:
        res = db.execute(update(WorkflowRun).where(
            WorkflowRun.status == "running", WorkflowRun.heartbeat_at < cutoff,
        ).values(status="queued", queued_at=datetime.now(UTC)))
        db.commit()
        return res.rowcount or 0


def drain(limit: int = 20) -> int:
    """Execute queued runs synchronously until none are left (tests and CLI)."""
    done = 0
    while done < limit and (run_id := claim_next()):
        execute_run(run_id)
        done += 1
    return done


class Worker(threading.Thread):
    def __init__(self, poll_seconds: float = 1.0):
        super().__init__(name="workflow-worker", daemon=True)
        self.poll_seconds = poll_seconds
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        # On startup every 'running' run belongs to a process that no longer exists.
        recovered = requeue_stale(timedelta(0))
        if recovered:
            log.warning("re-queued %d interrupted workflow run(s)", recovered)
        ticks = 0
        while not self._stop.is_set():
            try:
                run_id = claim_next()
                if run_id:
                    execute_run(run_id)
                    continue
                ticks += 1
                if ticks % 60 == 0:
                    requeue_stale()
            except Exception:  # noqa: BLE001 - the worker must keep going
                log.exception("workflow worker iteration failed")
            self._stop.wait(self.poll_seconds)
