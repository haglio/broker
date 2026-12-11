from __future__ import annotations

import logging

from osr2_broker.session_failures import SessionFailures

MISSING_PORT = OSError("could not open port COM4")


def _failed_over_and_over(failures: SessionFailures, error: Exception, times: int) -> None:
    for _ in range(times):
        failures.failed(error, "COM4")


def _said(handler) -> list[tuple[str, str]]:
    return [(record.levelname, record.getMessage()) for record in handler.records]


def test_a_failure_is_not_said_while_the_osr2_may_turn_out_to_have_been_unplugged(recorded_logger):
    logger, handler = recorded_logger

    _failed_over_and_over(SessionFailures(logger), MISSING_PORT, 4)

    assert _said(handler) == []


def test_a_failure_the_osr2_was_unplugged_after_is_news_and_is_never_brought_up_again(recorded_logger):
    logger, handler = recorded_logger
    failures = SessionFailures(logger)

    _failed_over_and_over(failures, MISSING_PORT, 2)
    failures.unplugged("COM4")
    failures.opened()

    assert _said(handler) == [("INFO", "The OSR2 was unplugged from COM4")]


def test_a_session_that_opens_again_warns_of_the_first_thing_that_failed(recorded_logger):
    logger, handler = recorded_logger
    failures = SessionFailures(logger)
    what_ended_the_session = OSError("Write timeout")

    failures.failed(what_ended_the_session, "COM4")
    failures.failed(MISSING_PORT, "COM4")
    failures.opened()

    assert _said(handler) == [
        ("WARNING", "The serial session on COM4 failed while the OSR2 stayed plugged in, "
                    "and opened again after 2 failed attempt(s)")]
    assert handler.records[0].exc_info[1] is what_ended_the_session


def test_a_session_that_opens_with_nothing_failed_before_it_says_nothing(recorded_logger):
    logger, handler = recorded_logger

    SessionFailures(logger).opened()

    assert handler.records == []


def test_a_port_that_never_opens_is_one_error_with_its_traceback_then_a_count_every_sixty_since_a_traceback_a_retry_once_rolled_every_earlier_session_out_of_the_log(
        recorded_logger):
    logger, handler = recorded_logger

    _failed_over_and_over(SessionFailures(logger), MISSING_PORT, 121)

    assert _said(handler) == [
        ("ERROR", "The serial session on COM4 keeps failing while the OSR2 stays plugged in (5 attempts)"),
        ("WARNING", "The serial session on COM4 is still failing (60 attempts): could not open port COM4"),
        ("WARNING", "The serial session on COM4 is still failing (120 attempts): could not open port COM4"),
    ]
    assert [record.exc_info is not None for record in handler.records] == [True, False, False]


def test_a_different_failure_gets_its_own_traceback(recorded_logger):
    logger, handler = recorded_logger
    failures = SessionFailures(logger)
    denied = PermissionError(13, "Access is denied")

    _failed_over_and_over(failures, MISSING_PORT, 6)
    failures.failed(denied, "COM4")

    assert [record.exc_info[1] for record in handler.records] == [MISSING_PORT, denied]


def test_a_port_that_opens_after_all_closes_out_the_failures_already_said(recorded_logger):
    logger, handler = recorded_logger
    failures = SessionFailures(logger)
    _failed_over_and_over(failures, MISSING_PORT, 5)
    handler.records.clear()

    failures.opened()
    failures.opened()

    assert [(r.levelno, r.getMessage()) for r in handler.records] == [
        (logging.INFO, "Serial session opened after 5 failed attempt(s)")]
