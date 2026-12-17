"""Build jobs go through a queue so the API never runs Blender in a request."""

from __future__ import annotations

from typing import Protocol

from .config import Settings


class JobQueue(Protocol):
    def enqueue_build(self, build_id: str) -> None: ...
    def ping(self) -> bool: ...


class InlineQueue:
    """Runs the build immediately in the calling process. For tests and single-box installs."""

    def enqueue_build(self, build_id: str) -> None:
        from .jobs import run_build

        run_build(build_id)

    def ping(self) -> bool:
        return True


class RQQueue:
    def __init__(self, s: Settings):
        from redis import Redis
        from rq import Queue

        self.redis = Redis.from_url(s.redis_url)
        self.queue = Queue("builds", connection=self.redis, default_timeout=s.build_timeout_s + 60)

    def enqueue_build(self, build_id: str) -> None:
        self.queue.enqueue(
            "plinth_api.jobs.run_build", build_id, job_id=f"build-{build_id}", result_ttl=3600, failure_ttl=86400
        )

    def ping(self) -> bool:
        try:
            return bool(self.redis.ping())
        except Exception:
            return False


_queue: JobQueue | None = None


def get_queue() -> JobQueue:
    global _queue
    if _queue is None:
        from .config import get_settings

        s = get_settings()
        _queue = RQQueue(s) if s.queue == "rq" else InlineQueue()
    return _queue


def set_queue(q: JobQueue | None) -> None:
    global _queue
    _queue = q
