from __future__ import annotations

import argparse
import logging
import os
import socket
import subprocess
import threading
import time

import serial
from app_support import osr2_device
from app_support.cli import preparse_config_path
from app_support.file_channel import consume_command_file, publish_whole
from app_support.logging_utils import configure_logging, install_exception_logging
from app_support.osr2_slot import Osr2Slot
from app_support.ports import AUDIO_COMPANION, OSR2_SLOT
from app_support.threading_utils import start_daemon_thread
from app_support.win32 import mutex_name, put_this_process_at, try_acquire_mutex

from . import how_it_ended, idle_warning
from .activity import ActivityStamp
from .config import PROJECT_DIR, load_config
from .monitor import MonitorReading, MonitorState, load_idle_state, read_timestamp, run_monitor_poll
from .not_answering import NotAnsweringWatch
from .osr2_port import still_plugged_in, wait_for_the_osr2
from .ports import ensure_mfp_serial_port, resolve_virtual_port
from .power_on import PowerOnWatch
from .protocol import BrokerAutoController
from .question import DeviceQuestion
from .session import (
    BrokerSerialSession,
    DeviceWatches,
    Senders,
    SerialLink,
    SessionControls,
    SessionRuntime,
)
from .single_instance import MUTEX_BROKER
from .state_files import heartbeat_loop, state_loop, write_mode
from .win32 import ShutdownGuard

SERIAL_RETRY_DELAY_SECONDS = 1.0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="OSR2 serial broker with idle monitor.")
    ap.add_argument("--config", help="Path to a JSON config file.")
    return ap


def udp_send(sock: socket.socket, host: str, port: int, msg: str) -> None:
    sock.sendto(msg.encode("utf-8"), (host, port))


def is_retryable_serial_error(exc: BaseException) -> bool:
    return isinstance(exc, (serial.SerialException, PermissionError, OSError))


def _point_mfp_at(virtual_port: str, config, logger: logging.Logger) -> None:
    if config.mfp_config_path is None:
        logger.info("No mfp_config_path configured; leaving MFP's port alone")
        return
    try:
        ensure_mfp_serial_port(config.mfp_config_path, virtual_port, logger)
    except Exception:
        logger.exception("Could not update MFP serial port config")


def main(argv: list[str] | None = None) -> int:
    config = load_config(preparse_config_path(argv))
    logger = configure_logging("osr2_broker", config.log_file("broker"))
    install_exception_logging(logger)

    _mutex_handle = try_acquire_mutex(mutex_name(MUTEX_BROKER, config.config_path))
    if _mutex_handle is None:
        logger.info("Another broker instance is already running; exiting")
        return 0
    publish_whole(config.broker_checkout_file, str(PROJECT_DIR))
    if put_this_process_at(subprocess.ABOVE_NORMAL_PRIORITY_CLASS) is None:
        logger.warning("Windows would not put the Broker ahead of background work, so a busy computer "
                       "can make the OSR2's motion uneven")

    build_parser().parse_args(argv)
    virtual_port = resolve_virtual_port(config.mfp_config_path, config.virtual_port, logger)
    _point_mfp_at(virtual_port, config, logger)

    state_file = config.broker_mode_file
    broker_cmd_file = config.broker_cmd_file
    heartbeat_file = config.broker_heartbeat_file
    stop_event = threading.Event()
    broker_paused = threading.Event()
    connected = threading.Event()
    auto_mode = BrokerAutoController(
        state_file=state_file,
        udp_target=(config.udp_host, config.udp_port),
        sound_target=(config.udp_host, AUDIO_COMPANION),
        logger=logger,
        write_mode=write_mode,
        udp_send=udp_send,
    )
    slot = Osr2Slot(port=OSR2_SLOT, logger=logger, start_thread=start_daemon_thread)
    session = BrokerSerialSession(
        link=SerialLink(
            serial_factory=serial.Serial,
            virtual_port=virtual_port,
            baud=config.baud,
            is_retryable_error=is_retryable_serial_error,
        ),
        controls=SessionControls(
            broker_cmd_file=broker_cmd_file,
            consume_command=consume_command_file,
            stop_event=stop_event,
            broker_paused=broker_paused,
            connected_event=connected,
        ),
        watches=DeviceWatches(
            device_on=lambda: osr2_device.switched_on(config.state_dir),
            rx_activity=ActivityStamp(config.osr2_serial_rx_file),
            tx_activity=ActivityStamp(config.osr2_serial_tx_file),
            power_on=PowerOnWatch(rx_stamp_file=config.osr2_serial_rx_file,
                                  monotonic=time.monotonic),
            question=DeviceQuestion(answer_file=config.osr2_serial_answer_file,
                                    monotonic=time.monotonic, logger=logger),
            not_answering=NotAnsweringWatch(stamp_file=config.osr2_not_answering_file,
                                            monotonic=time.monotonic, logger=logger),
        ),
        runtime=SessionRuntime(logger=logger, start_thread=start_daemon_thread,
                               monotonic=time.monotonic, sleep=time.sleep),
        senders=Senders(auto_mode=auto_mode, slot=slot, tcode_udp_port=config.tcode_udp_port),
    )

    write_mode(state_file, "0", logger)

    udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    heartbeat_thread = start_daemon_thread(
        target=heartbeat_loop,
        args=(heartbeat_file, stop_event, logger),
        kwargs={"connected": connected},
        name="broker-heartbeat",
    )
    state_thread = start_daemon_thread(
        target=state_loop,
        args=(config.broker_state_file, stop_event),
        kwargs={"connected": connected, "pid": os.getpid(),
                "reading": lambda: (osr2_device.mode(config.state_dir), osr2_device.trouble(config.state_dir))},
        name="broker-state",
    )

    _start_monitor(config, auto_mode, logger)

    logger.info("Starting broker on %s", virtual_port)
    logger.info("Genau UDP target: %s:%s", config.udp_host, config.udp_port)
    logger.info("T-Code UDP listener: 127.0.0.1:%s", config.tcode_udp_port)
    slot.start()

    try:
        osr2_port = None
        while (osr2_port := wait_for_the_osr2(stop_event, logger, last_port=osr2_port,
                                              not_found=config.osr2_not_found_file)) is not None:
            should_retry = session.run(udp_sock, osr2_port)
            if not should_retry or stop_event.is_set():
                break
            time.sleep(SERIAL_RETRY_DELAY_SECONDS)
            _say_why_the_session_ended(session.ended_by, osr2_port, logger)
    except KeyboardInterrupt:
        logger.info("Broker interrupted")
    finally:
        stop_event.set()
        slot.close()
        heartbeat_thread.join(timeout=1.0)
        state_thread.join(timeout=1.0)
        udp_sock.close()

    return 0


def _say_why_the_session_ended(error: BaseException | None, osr2_port: str,
                               logger: logging.Logger) -> None:
    if error is None:
        return
    if still_plugged_in(osr2_port):
        logger.warning("The serial session on %s failed while the OSR2 stayed plugged in; "
                       "opening it again", osr2_port, exc_info=error)
    else:
        logger.info("The OSR2 was unplugged from %s", osr2_port)


MONITOR_POLL_INTERVAL_MS = 10_000


def _start_monitor(config, auto_mode, logger: logging.Logger) -> None:
    idle_threshold = config.idle_minutes * 60.0
    tx_file = config.osr2_serial_tx_file
    idle_state_file = config.osr2_idle_state_file

    idle_since, warned = load_idle_state(idle_state_file, now=time.time())
    state = MonitorState(
        idle_threshold=idle_threshold,
        idle_since=idle_since,
        warned=warned,
    )

    def _show_idle_warning():
        logger.info("OSR2 idle for %.0f minutes — showing the idle warning", idle_threshold / 60)

        def _show_and_acknowledge():
            ended = idle_warning.show_until_closed(config)
            said = ended.stderr.strip()
            logger.log(how_it_ended.level(ended.returncode),
                       "Idle warning ended: %s%s",
                       how_it_ended.said(ended.returncode), f"\n{said}" if said else "")
            state.acknowledge()

        threading.Thread(target=_show_and_acknowledge, daemon=True).start()

    def _say_whether_the_osr2_is_heard(heard: bool):
        if heard:
            logger.info("OSR2 heard: counted as switched on, so the idle warning can come")
        else:
            logger.info("OSR2 not heard: counted as switched off, "
                        "so no idle warning comes until it is heard again")

    def poll():
        now = time.time()
        run_monitor_poll(
            state,
            MonitorReading(
                now=now,
                device_on=osr2_device.switched_on(config.state_dir, now=now),
                last_tx=read_timestamp(tx_file),
                auto_active=auto_mode.is_active,
            ),
            idle_state_file=idle_state_file,
            on_warning=_show_idle_warning,
            on_heard=_say_whether_the_osr2_is_heard,
        )

    def should_block_shutdown():
        device_on = osr2_device.switched_on(config.state_dir)
        if device_on:
            logger.info("Shutdown blocked — OSR2 is still on")
        return device_on

    guard = ShutdownGuard(
        should_block_fn=should_block_shutdown,
        poll_fn=poll,
        poll_interval_ms=MONITOR_POLL_INTERVAL_MS,
        block_reason="Your OSR2 is still powered on! Turn it off before shutting down.",
    )

    logger.info("Monitor started (idle threshold: %.0f min)", config.idle_minutes)
    start_daemon_thread(target=guard.run, name="monitor-guard")


if __name__ == "__main__":
    raise SystemExit(main())
