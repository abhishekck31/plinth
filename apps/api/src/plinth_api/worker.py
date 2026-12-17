"""``python -m plinth_api.worker``: run build jobs from Redis."""

from __future__ import annotations

import logging

from redis import Redis
from rq import Queue, Worker

from .config import get_settings
from .db import init_engine


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    init_engine(s.database_url)
    conn = Redis.from_url(s.redis_url)
    Worker([Queue("builds", connection=conn)], connection=conn).work(with_scheduler=False)


if __name__ == "__main__":
    main()
