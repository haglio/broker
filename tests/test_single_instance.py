from __future__ import annotations

import subprocess
import sys
import uuid

from app_support.one_copy import Machine, OneCopy
from app_support.win32 import release_mutex, share_mutex

from osr2_broker.single_instance import (
    MUTEX_BROKER,
    MUTEX_IDLE_WARNING,
    MUTEX_TRAY,
    claim_the_one,
    held_by_a_running_copy,
)


def test_the_names_stay_as_they_are_so_a_broker_from_before_a_change_still_refuses_a_second():
    assert (MUTEX_BROKER, MUTEX_TRAY, MUTEX_IDLE_WARNING) == (
        "Global\\OSR2Broker", "Global\\OSR2Broker.Tray", "Global\\OSR2Broker.IdleWarning")


def _written_down_as_held_by_a_copy_that_has_ended(name: str) -> None:
    ended = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                           capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    OneCopy(name, claim=lambda name: 1, machine=Machine(started=lambda pid: 1, me=int(ended.stdout))).claim()


def test_a_broker_that_has_ended_gives_up_its_name_though_windows_still_holds_it():
    name = f"Local\\OSR2BrokerTest.Ended.{uuid.uuid4().hex}"
    _written_down_as_held_by_a_copy_that_has_ended(name)
    still_held = share_mutex(name)
    try:
        assert claim_the_one(name) is not None, (
            "a broker stuck in Windows after it was ended keeps the OSR2 from moving until the computer restarts")
    finally:
        release_mutex(still_held)


def test_a_running_broker_keeps_its_name():
    name = f"Local\\OSR2BrokerTest.Running.{uuid.uuid4().hex}"
    first = claim_the_one(name)
    try:
        assert first is not None
        assert claim_the_one(name) is None
    finally:
        release_mutex(first)


def test_a_name_windows_still_holds_for_a_copy_that_has_ended_is_not_a_running_copy():
    name = f"Local\\OSR2BrokerTest.Lingering.{uuid.uuid4().hex}"
    _written_down_as_held_by_a_copy_that_has_ended(name)
    still_held = share_mutex(name)
    try:
        assert not held_by_a_running_copy(name), (
            "the tray would leave the OSR2 without a broker, and the broker would never start Evolver again")
    finally:
        release_mutex(still_held)


def test_a_name_held_by_a_running_copy_is_a_running_copy():
    name = f"Local\\OSR2BrokerTest.Held.{uuid.uuid4().hex}"
    held = claim_the_one(name)
    try:
        assert held_by_a_running_copy(name)
    finally:
        release_mutex(held)
