from __future__ import annotations

from app_support.one_copy import OneCopy

MUTEX_BROKER = "Global\\OSR2Broker"
MUTEX_TRAY = "Global\\OSR2Broker.Tray"
MUTEX_IDLE_WARNING = "Global\\OSR2Broker.IdleWarning"


def claim_the_one(name: str) -> int | None:
    return OneCopy(name).claim()
