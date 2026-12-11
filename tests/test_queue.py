"""jobs 队列：去重、领取、完成、失败退避、重试、租约回收。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tgvault.db.models import Job
from tgvault.db.session import session_scope
from tgvault.sync import queue


def test_enqueue_dedup_and_claim():
    first = queue.enqueue("download", {"x": 1}, dedup_key="d1")
    again = queue.enqueue("download", {"x": 2}, dedup_key="d1")
    assert first == again

    jobs = queue.claim(limit=5)
    assert len(jobs) == 1
    assert jobs[0].id == first
    assert jobs[0].status == "running"
    assert jobs[0].attempts == 1

    queue.finish(first)
    assert queue.list_jobs()[0].status == "done"


def test_fail_marks_failed_after_max_attempts():
    job_id = queue.enqueue("download", {}, max_attempts=1)
    assert len(queue.claim()) == 1
    queue.fail(job_id, "boom")
    job = queue.list_jobs()[0]
    assert job.status == "failed"
    assert job.last_error == "boom"


def test_retry_resets_job():
    job_id = queue.enqueue("download", {}, max_attempts=1)
    assert len(queue.claim()) == 1
    queue.fail(job_id, "boom")
    assert queue.retry(job_id) is True
    job = queue.list_jobs()[0]
    assert job.status == "pending"
    assert job.attempts == 0
    assert job.last_error is None


def test_fail_honors_retry_after():
    job_id = queue.enqueue("download", {})
    assert len(queue.claim()) == 1
    before = datetime.now(timezone.utc)
    queue.fail(job_id, "429", retry_after=42)
    job = queue.list_jobs()[0]
    assert job.status == "pending"
    run_at = job.next_run_at
    if run_at.tzinfo is None:
        run_at = run_at.replace(tzinfo=timezone.utc)
    assert run_at >= before + timedelta(seconds=40)


def test_reap_stale_running_jobs():
    job_id = queue.enqueue("download", {})
    assert len(queue.claim()) == 1
    with session_scope() as db:
        row = db.get(Job, job_id)
        row.locked_until = datetime.now(timezone.utc) - timedelta(seconds=5)

    assert queue.reap_stale() == 1
    assert queue.list_jobs()[0].status == "pending"
