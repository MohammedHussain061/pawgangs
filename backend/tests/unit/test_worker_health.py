"""Unit tests for standalone notification worker heartbeat and healthcheck."""

import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.exc import OperationalError

from scripts.notification_worker import check_worker_health, write_heartbeat


@pytest.mark.asyncio
async def test_worker_healthcheck_passes_with_fresh_heartbeat_and_deps(tmp_path: Path) -> None:
    hb = tmp_path / "worker_hb"
    write_heartbeat(hb)

    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(return_value=MagicMock())
    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("scripts.notification_worker.check_redis", new=AsyncMock(return_value=True)),
        patch("scripts.notification_worker.AsyncSessionLocal", return_value=mock_ctx),
    ):
        assert await check_worker_health(heartbeat_file=hb, max_age_seconds=45.0) is True


@pytest.mark.asyncio
async def test_worker_healthcheck_fails_when_heartbeat_missing(tmp_path: Path) -> None:
    hb = tmp_path / "missing_hb"
    with patch("scripts.notification_worker.check_redis", new=AsyncMock(return_value=True)):
        assert await check_worker_health(heartbeat_file=hb, max_age_seconds=45.0) is False


@pytest.mark.asyncio
async def test_worker_healthcheck_fails_when_heartbeat_stale(tmp_path: Path) -> None:
    hb = tmp_path / "stale_hb"
    hb.write_text(f"{time.time() - 120.0:.6f}", encoding="utf-8")
    with patch("scripts.notification_worker.check_redis", new=AsyncMock(return_value=True)):
        assert await check_worker_health(heartbeat_file=hb, max_age_seconds=45.0) is False


@pytest.mark.asyncio
async def test_worker_healthcheck_fails_when_redis_down(tmp_path: Path) -> None:
    hb = tmp_path / "worker_hb"
    write_heartbeat(hb)
    with patch("scripts.notification_worker.check_redis", new=AsyncMock(return_value=False)):
        assert await check_worker_health(heartbeat_file=hb, max_age_seconds=45.0) is False


@pytest.mark.asyncio
async def test_worker_healthcheck_fails_when_db_down(tmp_path: Path) -> None:
    hb = tmp_path / "worker_hb"
    write_heartbeat(hb)

    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(side_effect=OperationalError("SELECT 1", {}, Exception("down")))
    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_session)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)

    with (
        patch("scripts.notification_worker.check_redis", new=AsyncMock(return_value=True)),
        patch("scripts.notification_worker.AsyncSessionLocal", return_value=mock_ctx),
    ):
        assert await check_worker_health(heartbeat_file=hb, max_age_seconds=45.0) is False
