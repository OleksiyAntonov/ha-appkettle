# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
"""Opt-in, bounded local protocol journal without additional kettle traffic."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import time
from uuid import uuid4

from homeassistant.core import HomeAssistant

from aioappkettle import AppKettleClient, ProtocolEvent, __version__ as library_version

from .const import LOGGER

MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 4
QUEUE_SIZE = 2048
BATCH_SIZE = 100


class ProtocolJournal:
    """Drain library observations to rotating JSONL files outside the event loop."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: AppKettleClient,
        path: Path,
        on_change: Callable[[], None],
    ) -> None:
        """Create no files and attach no listener until explicitly enabled."""
        self.hass = hass
        self.client = client
        self.path = path
        self.on_change = on_change
        self.error: str | None = None
        self._queue: asyncio.Queue[ProtocolEvent] = asyncio.Queue(maxsize=QUEUE_SIZE)
        self._handler: RotatingFileHandler | None = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._capture_id = ""
        self._stop_requested: ProtocolEvent | None = None

    @property
    def enabled(self) -> bool:
        """Return whether the writer is actually running, not merely requested."""
        return self._task is not None and not self._task.done()

    def _open(self) -> RotatingFileHandler:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return RotatingFileHandler(
            self.path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
        )

    def _marker(self, event: str, **data: str | int | float | bool | None) -> ProtocolEvent:
        return ProtocolEvent(
            event=event,
            time=datetime.now(UTC).isoformat(timespec="milliseconds"),
            monotonic_s=time.monotonic(),
            session=0,
            data=data,
        )

    async def async_start(self) -> None:
        """Enable the journal; propagate file errors to the user without connecting."""
        async with self._lock:
            if self.enabled:
                return
            try:
                self._handler = await self.hass.async_add_executor_job(self._open)
            except OSError as err:
                self.error = str(err)
                self.on_change()
                raise
            self.error = None
            self._capture_id = uuid4().hex
            self._queue = asyncio.Queue(maxsize=QUEUE_SIZE)
            self._stop_requested = None
            self._queue.put_nowait(
                self._marker(
                    "capture_started",
                    library_version=library_version,
                    connected=self.client.connected,
                    push_timeout_s=self.client.push_timeout,
                    heartbeat_enabled=False,
                )
            )
            self.client.set_protocol_queue(self._queue)
            self._task = self.hass.async_create_background_task(
                self._async_write(), "AppKettle protocol journal"
            )
            self.on_change()

    def _write(self, events: list[ProtocolEvent]) -> None:
        handler = self._handler
        if handler is None:
            raise OSError("Protocol journal is not open")
        for event in events:
            line = json.dumps(
                {
                    "schema": 1,
                    "capture_id": self._capture_id,
                    "event": event.event,
                    "time": event.time,
                    "monotonic_s": event.monotonic_s,
                    "session": event.session,
                    "data": dict(event.data),
                },
                separators=(",", ":"),
            )
            record = logging.makeLogRecord({"msg": line})
            if handler.shouldRollover(record):
                handler.doRollover()
            if handler.stream is None:
                raise OSError("Protocol journal stream is closed")
            # Handler.emit catches write errors; write directly to surface them.
            handler.stream.write(line + "\n")
        handler.flush()

    async def _async_write(self) -> None:
        try:
            while True:
                events = [await self._queue.get()]
                while len(events) < BATCH_SIZE and not self._queue.empty():
                    events.append(self._queue.get_nowait())
                await self.hass.async_add_executor_job(self._write, events)
                if any(event.event == "capture_stopped" for event in events):
                    break
                if self._stop_requested is not None and self._queue.empty():
                    await self.hass.async_add_executor_job(self._write, [self._stop_requested])
                    break
        except OSError as err:
            self.error = str(err)
            LOGGER.error("AppKettle protocol journal stopped after a file error: %s", err)
        finally:
            self.client.set_protocol_queue(None)
            if self._handler is not None:
                try:
                    await self.hass.async_add_executor_job(self._handler.close)
                except OSError as err:
                    self.error = str(err)
                    LOGGER.error("Could not close the AppKettle protocol journal: %s", err)
                self._handler = None
            self._task = None
            self.on_change()

    async def async_stop(self, reason: str = "user") -> None:
        """Detach first, then flush queued observations and a final stop marker."""
        async with self._lock:
            self.client.set_protocol_queue(None)
            task = self._task
            if task is not None:
                if not task.done():
                    self._stop_requested = self._marker("capture_stopped", reason=reason)
                    if self._queue.empty():
                        self._queue.put_nowait(self._stop_requested)
                await task
                self._task = None
            self.on_change()
