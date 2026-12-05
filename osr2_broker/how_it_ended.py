import logging

WINDOWS_ENDED_IT = 0x40010004


def level(code: int) -> int:
    return logging.INFO if code in (0, WINDOWS_ENDED_IT) else logging.WARNING


def said(code: int) -> str:
    if code == WINDOWS_ENDED_IT:
        return f"Windows ended it as the computer signed out or shut down (exit code {code:#x})"
    return f"exit code {code:#x}"
