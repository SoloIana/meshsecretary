from __future__ import annotations

import logging
import re
import signal
import time
from importlib import import_module
from pathlib import Path

from meshsecretary.config import Settings
from meshsecretary.packets import (
    extract_text,
    format_log_line,
    packet_from_local_node,
    reply_channel,
    reply_destination,
    sender_names,
)


class MeshSecretaryApp:
    _COMMAND_PATTERN = re.compile(r"^(?P<prefix>\S?)(?P<command>[A-Za-z]+)(?:\s+(?P<args>.*))?$")

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._keep_running = True
        self._interface = None
        self._local_node_num: int | None = None

    def run(self) -> None:
        from pubsub import pub

        pub.subscribe(self.on_text_message, "meshtastic.receive.text")
        pub.subscribe(self.on_connection_established, "meshtastic.connection.established")
        pub.subscribe(self.on_connection_lost, "meshtastic.connection.lost")

        self._install_signal_handlers()
        self._log_connection_target()

        try:
            self._interface = self._build_interface()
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

        destination = reply_destination(packet)
        if destination is None:
            logging.warning("Received a text message without reply routing information")
            return

        try:
            reply_text = self._format_reply_message(packet, interface)
        except Exception:
            logging.exception("Failed to render auto-reply template for %s", destination)
            return

        channel_index = reply_channel(packet)
        try:
            interface.sendText(
                reply_text,
                destinationId=destination,
                channelIndex=channel_index,
            )
            logging.info("Auto-replied to %s on channel %s", destination, channel_index)
        except Exception:
            logging.exception("Failed to send auto-reply to %s", destination)

    def _append_log_line(self, line: str) -> None:
        log_path = Path(self.settings.log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(f"{line}\n")
        logging.info("Logged received message to %s", log_path)

    def _format_reply_message(self, packet, interface) -> str:
        command_reply = self._format_command_reply(packet)
        if command_reply is not None:
            return command_reply

        long_name, short_name = sender_names(packet, interface)
        return self.settings.reply_message.format(
            long_name=long_name,
            short_name=short_name,
        )

    def _format_command_reply(self, packet) -> str | None:
        message_text = extract_text(packet).strip()
        if not message_text:
            return None

        match = self._COMMAND_PATTERN.match(message_text)
        if match is None or match.group("prefix") != self.settings.command_prefix:
            return None

        command = match.group("command").lower()
        args = (match.group("args") or "").strip()

        if command == "echo":
            return self.settings.command_echo_reply.format(message=args)
        if command == "intro":
            if args:
                return self.settings.command_intro_reply_with_name.format(name=args)
            return self.settings.command_intro_reply_without_name
        if command == "cmd":
            return self.settings.command_list_reply
        return None

    def _build_interface(self):
        if self.settings.transport == "serial":
            serial_interface = import_module("meshtastic.serial_interface")
            kwargs = {"timeout": self.settings.connect_timeout_seconds}
            if self.settings.serial_port is not None:
                kwargs["devPath"] = self.settings.serial_port
            return serial_interface.SerialInterface(**kwargs)

        tcp_interface = import_module("meshtastic.tcp_interface")
        return tcp_interface.TCPInterface(
            hostname=self.settings.host,
            portNumber=self.settings.port,
            timeout=self.settings.connect_timeout_seconds,
        )

    def _log_connection_target(self) -> None:
        if self.settings.transport == "serial":
            if self.settings.serial_port is None:
                logging.info(
                    "Connecting to Meshtastic node over USB serial using auto-discovery"
                )
                return
            logging.info(
                "Connecting to Meshtastic node over USB serial at %s",
                self.settings.serial_port,
            )
            return

        logging.info(
            "Connecting to Meshtastic node over TCP at %s:%s",
            self.settings.host,
            self.settings.port,
        )

    def _install_signal_handlers(self) -> None:
        signal.signal(signal.SIGINT, self._handle_stop_signal)
        signal.signal(signal.SIGTERM, self._handle_stop_signal)

    def _handle_stop_signal(self, signum, frame) -> None:
        logging.info("Stopping after signal %s", signum)
        self._keep_running = False
