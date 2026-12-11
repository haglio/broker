from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path

from app_support import broker_state
from app_support.broker_state import BrokerState
from app_support.file_channel import publish_whole
from app_support.osr2_device import Osr2Mode, Osr2Trouble


class BrokerMode(StrEnum):
    CONTROL = "0"
    AUTO = "1"


def write_mode(path: Path, mode: BrokerMode, logger: logging.Logger, *,
               publish=publish_whole) -> None:
    if not publish(path, str(mode)):
        logger.error("Failed to write mode file %s", path)


def state_loop(
    path: Path, stop_event: threading.Event, *, connected: threading.Event, pid: int,
    reading: Callable[[], tuple[Osr2Mode, Osr2Trouble | None]], sleep=time.sleep, publish=broker_state.publish,
) -> None:
    last = None
    while not stop_event.is_set():
        mode, trouble = reading()
        now = BrokerState(pid=pid, mode=mode, trouble=trouble, connected=connected.is_set())
        if now != last and publish(path, now):
            last = now
        sleep(0.5)
