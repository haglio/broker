from __future__ import annotations

import os
import subprocess
import time

from app_support.subprocess_utils import hidden_subprocess_kwargs, on_its_own_installs
from app_support.win32 import release_mutex
from PySide6.QtCore import QTimer

from .process_names import end_the_processes_running
from .single_instance import MUTEX_TRAY, claim_the_one

FLAG = "BROKER_BRANCH_SESSION"
HAND_BACK_AFTER_MINUTES = 60
PATIENCE_SECONDS = 10.0
_RETRY_SECONDS = 0.2


def take_the_flag() -> bool:
    return os.environ.pop(FLAG, None) == "1"


def take_the_tray_over(*, claim=claim_the_one, end_the_other_trays,
                       sleep=time.sleep, clock=time.monotonic) -> int | None:
    deadline = clock() + PATIENCE_SECONDS
    while (handle := claim(MUTEX_TRAY)) is None:
        if clock() >= deadline:
            return None
        end_the_other_trays()
        sleep(_RETRY_SECONDS)
    return handle


def end_the_other_trays() -> None:
    end_the_processes_running("osr2_broker.tray", sparing=(os.getpid(), os.getppid()))


def let_go_of(claim: int) -> None:
    release_mutex(claim)


def start_the_production_tray(config) -> None:
    environment = on_its_own_installs()
    environment.pop(FLAG, None)
    subprocess.Popen(["wscript.exe", str(config.project_dir / "launch_broker_tray.vbs")],
                     cwd=str(config.project_dir), env=environment,
                     **hidden_subprocess_kwargs())


def hand_back(config, claim: int, *, release=let_go_of,
              start_the_production_tray=start_the_production_tray) -> None:
    release(claim)
    start_the_production_tray(config)


def hand_back_later(quit_the_preview) -> QTimer:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(HAND_BACK_AFTER_MINUTES * 60_000)
    timer.timeout.connect(quit_the_preview)
    timer.start()
    return timer
