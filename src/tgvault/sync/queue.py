"""基于 jobs 表的轻量队列（无外部依赖）。

- `dedup_key` 去重：同一 key 在 pending/running/done 时不再入队。
- `locked_until` 可见性超时：worker 领取后持有租约，崩溃后由 `reap_stale` 回收。
- 退避重试：失败按 BACKOFF 指数退避，超过 max_attempts 标记 failed。
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update

from tgvault.db.models import Job
from tgvault.db.session import session_scope

BACKOFF = [60, 300, 1800, 7200, 21600]  # 秒
LOCK_TIMEOUT = 300
WORKER_ID = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"


def enqueue(
    job_type: str,
    payload: dict,
    *,
    max_attempts: int = 5,
    dedup_key: str | None = None,
    priority: int = 100,
) -> int:
    with session_scope() as db:
        if dedup_key:
            existing = db.scalar(
                select(Job).where(
                    Job.dedup_key == dedup_key,
                    Job.status.in_(("pending", "running", "done", "failed")),
                )
            )
            if existing is not None:
                return existing.id
        job = Job(
            type=job_type,
            payload_json=payload,
            max_attempts=max_attempts,
            dedup_key=dedup_key,
            priority=priority,
        )
        db.add(job)
        db.flush()
        return job.id


def reap_stale() -> int:
    """回收租约过期的 running 任务（worker 崩溃）。"""
    now = datetime.now(timezone.utc)
    with session_scope() as db:
        result = db.execute(
            update(Job)
            .where(Job.status == "running", Job.locked_until < now)
            .values(status="pending", locked_by=None, locked_until=None)
        )
        return getattr(result, "rowcount", 0) or 0


def claim(limit: int = 5) -> list[Job]:
    """领取一批待执行任务并标记 running（带租约）。"""
    reap_stale()
    now = datetime.now(timezone.utc)
    with session_scope() as db:
        stmt = (
            select(Job)
            .where(Job.status == "pending", Job.next_run_at <= now)
            .order_by(Job.priority, Job.id)
            .limit(limit)
        )
        jobs = list(db.scalars(stmt))
        for job in jobs:
            job.status = "running"
            job.attempts += 1
            job.locked_by = WORKER_ID
            job.locked_until = now + timedelta(seconds=LOCK_TIMEOUT)
        return jobs


def finish(job_id: int) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job:
            job.status = "done"
            job.last_error = None
            job.locked_by = None
            job.locked_until = None


def fail(job_id: int, error: str, *, retry_after: float | None = None) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.last_error = error[:2000]
        job.locked_by = None
        job.locked_until = None
        if job.attempts >= job.max_attempts:
            job.status = "failed"
        else:
            job.status = "pending"
            delay = retry_after if retry_after is not None else BACKOFF[
                min(job.attempts - 1, len(BACKOFF) - 1)
            ]
            job.next_run_at = datetime.now(timezone.utc) + timedelta(seconds=float(delay))


def retry(job_id: int) -> bool:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return False
        job.status = "pending"
        job.attempts = 0
        job.last_error = None
        job.locked_by = None
        job.locked_until = None
        job.next_run_at = datetime.now(timezone.utc)
        return True


def list_jobs(status: str | None = None, limit: int = 100) -> list[Job]:
    with session_scope() as db:
        stmt = select(Job).order_by(Job.id.desc()).limit(limit)
        if status:
            stmt = stmt.where(Job.status == status)
        return list(db.scalars(stmt))


def stats() -> dict[str, int]:
    with session_scope() as db:
        rows = db.execute(select(Job.status, func.count()).group_by(Job.status)).all()
        return {status: count for status, count in rows}
