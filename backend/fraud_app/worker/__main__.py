"""Run the background worker: python -m fraud_app.worker"""

import logging
import signal
import threading

import boto3
import psycopg
import redis
from psycopg_pool import PoolTimeout

from fraud_app.agent.client import make_client
from fraud_app.auth.sessions import Limits
from fraud_app.config import WorkerSettings
from fraud_app.db.session import open_pool
from fraud_app.worker import Worker

THREADS = 4
IDLE_SECONDS = 1
METRIC_SECONDS = 60
TROUBLE_SECONDS = 5

log = logging.getLogger("fraud_app.worker")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    settings = WorkerSettings()
    client, model = make_client(settings)
    pool = open_pool(settings.database_url)
    cache = redis.Redis.from_url(settings.cache_url, decode_responses=True, socket_timeout=2)
    worker = Worker(pool, Limits(cache), client, model, settings.agent_effort)
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())

    def loop() -> None:
        while not stop.is_set():
            try:
                if not worker.do_one():
                    stop.wait(IDLE_SECONDS)
            except (psycopg.Error, PoolTimeout, redis.RedisError) as error:
                log.warning("Database or cache unavailable: %s", type(error).__name__)
                stop.wait(TROUBLE_SECONDS)
            except Exception:
                # The job is tried once more, then falls back to the rules.
                log.exception("Review failed")
                stop.wait(TROUBLE_SECONDS)

    def report() -> None:
        """Tell CloudWatch how many charges wait, so AWS can add or remove workers."""
        cloudwatch = boto3.client("cloudwatch", region_name=settings.aws_region)
        while not stop.wait(METRIC_SECONDS):
            try:
                with pool.connection() as db:
                    waiting = db.execute("SELECT app_waiting_reviews() AS n").fetchone()["n"]
                metric = {"MetricName": "WaitingReviews", "Value": waiting, "Unit": "Count"}
                cloudwatch.put_metric_data(
                    Namespace=settings.metrics_namespace, MetricData=[metric]
                )
            except Exception as error:  # reviews go on without the number
                log.warning("Could not report the queue length: %s", type(error).__name__)

    log.info("Worker started. Agents: %s", model)
    threads = [threading.Thread(target=loop) for _ in range(THREADS)]
    if settings.metrics_namespace:
        threads.append(threading.Thread(target=report))
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    pool.close()


if __name__ == "__main__":
    main()
