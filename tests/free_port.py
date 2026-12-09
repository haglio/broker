from __future__ import annotations

import socket

_SOCKET_HELD_BEFORE_A_PATCH_TAKES_THE_SAME_OBJECT = socket.socket


def free_udp_port() -> int:
    probe = _SOCKET_HELD_BEFORE_A_PATCH_TAKES_THE_SAME_OBJECT(socket.AF_INET, socket.SOCK_DGRAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port
