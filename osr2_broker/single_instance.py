from __future__ import annotations

from app_support.one_copy import OneCopy
from app_support.win32 import is_mutex_held

MUTEX_BROKER = "Global\\OSR2Broker"
MUTEX_TRAY = "Global\\OSR2Broker.Tray"
MUTEX_IDLE_WARNING = "Global\\OSR2Broker.IdleWarning"


def claim_the_one(name: str) -> int | None:
    return OneCopy(name).claim()


def held_by_a_running_copy(name: str, *, is_held=is_mutex_held) -> bool:
    return is_held(name) and not OneCopy(name).the_holder_has_ended()
