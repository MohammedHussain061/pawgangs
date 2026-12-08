"""Dedicated standalone notification outbox worker process."""

import asyncio
import logging
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.logging import setup_logging
from app.infrastructure.db import AsyncSessionLocal, engine
from app.infrastructure.redis import check_redis, redis_client
from app.modules.notifications.services import process_outbox_queue

setup_logging()
logger = logging.getLogger("notification_worker")

# Configurable shutdown timeout (seconds)
SHUTDOWN_TIMEOUT = float(os.environ.get("WORKER_SHUTDOWN_TIMEOUT", "30.0"))
# Poll interval between processing cycles (seconds)
POLL_INTERVAL = float(os.environ.get("WORKER_POLL_INTERVAL", "10.0"))
# Heartbeat file updated after each completed worker loop iteration
HEARTBEAT_FILE = Path(
    os.environ.get(
        "WORKER_HEARTBEAT_FILE",
        str(Path(tempfile.gettempdir()) / "pawgangs_worker_heartbeat"),
    )
)
HEARTBEAT_MAX_AGE_SECONDS = float(
    os.environ.get("WORKER_HEARTBEAT_MAX_AGE", str(max(POLL_INTERVAL * 3, 45.0)))
)


def write_heartbeat(heartbeat_file: Path = HEARTBEAT_FILE) -> None:
    """Persist current monotonic wall-clock timestamp after a completed poll cycle."""
    heartbeat_file.parent.mkdir(parents=True, exist_ok=True)
    heartbeat_file.write_text(f"{time.time():.6f}", encoding="utf-8")


async def check_worker_health(
    heartbeat_file: Path = HEARTBEAT_FILE,
    max_age_seconds: float = HEARTBEAT_MAX_AGE_SECONDS,
) -> bool:
    """Verify worker loop heartbeat freshness plus Redis and PostgreSQL connectivity."""
    try:
        if not heartbeat_file.exists():
            return False
        last_beat = float(heartbeat_file.read_text(encoding="utf-8").strip())
        age = time.time() - last_beat
        if age < 0 or age > max_age_seconds:
            return False
    except (OSError, ValueError):
        return False

    if not await check_redis():
        return False

    try:
        async with AsyncSessionLocal() as session:
            await asyncio.wait_for(session.execute(text("SELECT 1")), timeout=3.0)
    except (TimeoutError, OSError, SQLAlchemyError):
        return False

    return True


async def main() -> None:
    if settings.is_production:
        readiness_issues = settings.production_readiness_issues()
        if readiness_issues:
            raise RuntimeError(
                f"Production worker startup blocked by {len(readiness_issues)} readiness issue(s): "
                + "; ".join(readiness_issues)
            )
    elif settings.is_staging:
        readiness_issues = settings.staging_readiness_issues()
        if readiness_issues:
            raise RuntimeError(
                f"Staging worker startup blocked by {len(readiness_issues)} readiness issue(s): "
                + "; ".join(readiness_issues)
            )
    logger.info("Starting standalone notification outbox worker")
    logger.info(
        "Shutdown timeout: %ss, Poll interval: %ss", SHUTDOWN_TIMEOUT, POLL_INTERVAL
    )

    stop_event = asyncio.Event()
    shutdown_initiated = asyncio.Event()

    def _handle_stop_signal() -> None:
        if not shutdown_initiated.is_set():
            logger.info("Received termination signal, initiating graceful shutdown")
            shutdown_initiated.set()
            stop_event.set()
        else:
            logger.warning("Forced shutdown signal received, exiting immediately")
            # Second signal - force exit
            sys.exit(1)

    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _handle_stop_signal)

    # Track in-flight processing to ensure it completes
    in_flight_task: asyncio.Task | None = None

    try:
        while not stop_event.is_set():
            # Process one batch of outbox items
            try:
                async with AsyncSessionLocal() as session:
                    # This is the in-flight work we want to allow to complete
                    in_flight_task = asyncio.create_task(process_outbox_queue(session))
                    processed = await in_flight_task
                    in_flight_task = None
                    if processed > 0:
                        logger.info("Processed %d outbox notifications", processed)
                write_heartbeat()
            except asyncio.CancelledError:
                logger.info("Processing task cancelled during shutdown")
                break
            except (OSError, SQLAlchemyError) as exc:
                logger.debug("Database unreachable or query failed: %s", exc)
            except Exception as exc:  # noqa: BLE001
                logger.error("Unexpected worker exception: %s", exc)

            if stop_event.is_set():
                break

            # Wait for next poll interval or shutdown signal
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=POLL_INTERVAL)
            except TimeoutError:
                pass  # Normal poll interval elapsed

    finally:
        # Graceful shutdown: wait for in-flight work to complete
        if in_flight_task and not in_flight_task.done():
            logger.info(
                "Waiting for in-flight processing to complete (timeout: %ss)",
                SHUTDOWN_TIMEOUT,
            )
            try:
                await asyncio.wait_for(in_flight_task, timeout=SHUTDOWN_TIMEOUT)
                logger.info("In-flight processing completed")
            except TimeoutError:
                logger.warning(
                    "In-flight processing did not complete within %ss, cancelling",
                    SHUTDOWN_TIMEOUT,
                )
                in_flight_task.cancel()
                try:
                    await in_flight_task
                except asyncio.CancelledError:
                    pass

        # Clean up resources
        HEARTBEAT_FILE.unlink(missing_ok=True)
        logger.info("Closing database engine and Redis connections")
        await engine.dispose()
        await redis_client.aclose()

        logger.info("Standalone notification outbox worker stopped")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        # KeyboardInterrupt is handled by signal handler on Unix,
        # but on Windows it may reach here
        logger.info("Keyboard interrupt received, worker stopped")
        sys.exit(0)
