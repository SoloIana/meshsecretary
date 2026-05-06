from __future__ import annotations

import logging
import signal
import time
from pathlib import Path

from meshsecretary.config import Settings
from meshsecretary.packets import (
    extract_text,
    format_log_line,
    packet_from_local_node,
    sender_destination,
)


class MeshSecretaryApp:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._keep_running = True
        self._interface = None
        self._local_node_num: int | None = None

    def run(self) -> None:
        from pubsub import pub
        import meshtastic.tcp_interface

        pub.subscribe(self.on_text_message, "meshtastic.receive.text")
        pub.subscribe(self.on_connection_established, "meshtastic.connection.established")
        pub.subscribe(self.on_connection_lost, "meshtastic.connection.lost")

        self._install_signal_handlers()
        logging.info(
            "Connecting to Meshtastic node at %s:%s",
            self.settings.host,
            self.settings.port,
        )

        try:
            self._interface = meshtastic.tcp_interface.TCPInterface(
                hostname=self.settings.host,
                portNumber=self.settings.port,
                timeout=self.settings.connect_timeout_seconds,
            )
            while self._keep_running:
                time.sleep(self.settings.poll_interval_seconds)
        finally:
            if self._interface is not None:
                self._interface.close()
                self._interface = None

    def on_connection_established(self, interface, topic=None) -> None:
        my_info = getattr(interface, "myInfo", None)
        self._local_node_num = getattr(my_info, "my_node_num", None)
        logging.info(
            "Connected to Meshtastic node%s",
            "" if self._local_node_num is None else f" (local node {self._local_node_num})",
        )

    def on_connection_lost(self, interface=None, topic=None) -> None:
        logging.warning("Connection to Meshtastic node lost")

    def on_text_message(self, packet, interface) -> None:
        if packet_from_local_node(packet, self._local_node_num):
            logging.debug("Ignoring locally-originated text packet")
            return

        message_text = extract_text(packet)
        self._append_log_line(format_log_line(packet, message_text))

        destination = sender_destination(packet)
        if destination is None:
            logging.warning("Received a text message without sender information")
            return

        try:
            interface.sendText(self.settings.reply_message, destinationId=destination)
            logging.info("Auto-replied to %s", destination)
        except Exception:
            logging.exception("Failed to send auto-reply to %s", destination)

    def _append_log_line(self, line: str) -> None:
        log_path = Path(self.settings.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(f"{line}\n")
        logging.info("Logged received message to %s", log_path)

    def _install_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, self._handle_stop_signal)
        signal.signal(signal.SIGTERM, self._handle_stop_signal)

    def _handle_stop_signal(self, signum, frame) -> None:
        logging.info("Stopping after signal %s", signum)
        self._keep_running = False

