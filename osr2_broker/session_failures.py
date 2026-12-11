from __future__ import annotations

import logging

# Windows goes on listing a pulled-out adapter for up to about three seconds, refusing to open it.
ATTEMPTS_AN_UNPLUGGED_OSR2_CAN_TAKE = 5
SUMMARY_EVERY = 60


class SessionFailures:
    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger
        self._first: BaseException | None = None
        self._osr2_port = ""
        self._said: tuple[str, str] | None = None
        self._count = 0

    def failed(self, error: BaseException, osr2_port: str) -> None:
        self._first = self._first or error
        self._osr2_port = osr2_port
        self._count += 1
        if self._said is None and self._count < ATTEMPTS_AN_UNPLUGGED_OSR2_CAN_TAKE:
            return
        kind = (type(error).__name__, str(error))
        if kind != self._said:
            self._said = kind
            self._logger.error("The serial session on %s keeps failing while the OSR2 stays plugged in "
                               "(%d attempts)", osr2_port, self._count, exc_info=error)
        elif self._count % SUMMARY_EVERY == 0:
            self._logger.warning("The serial session on %s is still failing (%d attempts): %s",
                                 osr2_port, self._count, error)

    def unplugged(self, osr2_port: str) -> None:
        self._logger.info("The OSR2 was unplugged from %s", osr2_port)
        self._forget()

    def opened(self) -> None:
        if self._said is not None:
            self._logger.info("Serial session opened after %d failed attempt(s)", self._count)
        elif self._first is not None:
            self._logger.warning("The serial session on %s failed while the OSR2 stayed plugged in, and "
                                 "opened again after %d failed attempt(s)", self._osr2_port, self._count,
                                 exc_info=self._first)
        self._forget()

    def _forget(self) -> None:
        self._first, self._said, self._count = None, None, 0
