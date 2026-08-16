from __future__ import annotations

from contextlib import closing
import inspect
import logging
import re
import signal
import sqlite3
import time
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from typing import Dict, List, Optional

from meshsecretary.config import Settings, Transport
from meshsecretary.packets import (
    BROADCAST_ADDR,
    BROADCAST_NUM,
    extract_text,
    format_log_line,
    packet_from_local_node,
    reply_channel,
    reply_destination,
    sender_names,
)
from meshsecretary.security import verify_read_password


_NO_COMMAND_REPLY = object()
_MESHTASTIC_TEXT_PAYLOAD_LIMIT = 233
_COMMAND_FILES_DIR = Path("/var/lib/meshsecretary")


def _add_timeout_if_supported(interface_callable, kwargs: dict, timeout_seconds: float) -> None:
    try:
        signature = inspect.signature(interface_callable)
    except (TypeError, ValueError):
        return
    parameters = signature.parameters
    accepts_var_keyword = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()
    )
    if "timeout" in parameters or accepts_var_keyword:
        kwargs["timeout"] = timeout_seconds


class MeshSecretaryApp:
    _COMMAND_PATTERN = re.compile(r"^(?P<prefix>\S?)(?P<command>[A-Za-z]+)(?:\s+(?P<args>.*))?$")

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._keep_running = True
        self._interface = None
        self._local_node_num: Optional[int] = None
        self._command_password_sessions: Dict[str, float] = {}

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
        if self._is_command_message(message_text):
            self._append_log_line(format_log_line(packet, message_text))
        else:
            self._save_message_to_database(packet, interface, message_text)

        destination = reply_destination(packet)
        if destination is None:
            logging.warning("Received a text message without reply routing information")
            return

        try:
            reply_text = self._format_reply_message(packet, interface)
        except Exception:
            logging.exception("Failed to render auto-reply template for %s", destination)
            return

        if reply_text is _NO_COMMAND_REPLY:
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

    def _save_message_to_database(self, packet, interface, message_text: str) -> None:
        db_path = Path(self.settings.message_db_file)
        db_path.parent.mkdir(parents=True, exist_ok=True)

        sender_full, sender_short = sender_names(packet, interface)
        receive_time = datetime.now(timezone.utc).isoformat()

        with closing(sqlite3.connect(db_path)) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    sender_short TEXT NOT NULL,
                    sender_full TEXT NOT NULL,
                    text TEXT NOT NULL,
                    receive_time TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO messages (
                    sender_short,
                    sender_full,
                    text,
                    receive_time
                ) VALUES (?, ?, ?, ?)
                """,
                (sender_short, sender_full, message_text, receive_time),
                )

            connection.commit()
        logging.info("Saved received message to %s", db_path)

    def _format_reply_message(self, packet, interface):
        command_reply = self._format_command_reply(packet)
        if command_reply is not None:
            return command_reply

        long_name, short_name = sender_names(packet, interface)
        return self.settings.reply_message.format(
            long_name=long_name,
            short_name=short_name,
        )

    def _format_command_reply(self, packet):
        message_text = extract_text(packet).strip()
        match = self._match_command(message_text)
        if match is None:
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
            return self._format_cmd_command_reply(packet)
        if command == "read":
            return self._format_read_command_reply(packet, args)
        if command == "ls":
            return self._format_ls_command_reply(packet, args)
        if command == "cat":
            return self._format_cat_command_reply(packet, args)
        return None

    def _is_command_message(self, message_text: str) -> bool:
        return self._match_command(message_text.strip()) is not None

    def _format_read_command_reply(self, packet, args: str):
        if not self._is_direct_message(packet):
            logging.info("Ignoring read command received outside a direct message")
            return _NO_COMMAND_REPLY

        parts = args.split()
        if len(parts) == 1 and self._has_recent_command_auth(packet):
            password = None
            raw_skip_count = parts[0]
        elif len(parts) == 2:
            password, raw_skip_count = parts
        else:
            return f"Usage: {self.settings.command_prefix}read [password] <N>"
        try:
            skip_count = int(raw_skip_count)
        except ValueError:
            return f"Usage: {self.settings.command_prefix}read [password] <N>"

        if skip_count < 0:
            return f"Usage: {self.settings.command_prefix}read [password] <N>"
        access_error = self._verify_command_password(packet, password)
        if access_error is not None:
            return access_error

        return self._read_saved_messages(skip_count)

    def _format_cmd_command_reply(self, packet) -> str:
        if self._is_direct_message(packet):
            return self.settings.command_list_reply

        return "\n".join(
            line
            for line in self.settings.command_list_reply.splitlines()
            if not self._is_sensitive_command_list_line(line)
        )

    def _format_ls_command_reply(self, packet, args: str):
        if not self._is_direct_message(packet):
            logging.info("Ignoring ls command received outside a direct message")
            return _NO_COMMAND_REPLY

        parts = args.split()
        if not parts and self._has_recent_command_auth(packet):
            password = None
        elif len(parts) == 1:
            password = parts[0]
        else:
            return f"Usage: {self.settings.command_prefix}ls [password]"

        access_error = self._verify_command_password(packet, password)
        if access_error is not None:
            return access_error

        files = self._list_command_files()
        if not files:
            return "No files."
        return self._fit_lines_to_payload(files, empty_message="No files.")

    def _format_cat_command_reply(self, packet, args: str):
        if not self._is_direct_message(packet):
            logging.info("Ignoring cat command received outside a direct message")
            return _NO_COMMAND_REPLY

        parts = args.split()
        recent_auth = self._has_recent_command_auth(packet)
        if len(parts) == 1 and recent_auth:
            password = None
            filename = parts[0]
            start_line = 1
        elif len(parts) == 2 and recent_auth and self._looks_like_line_number(parts[1]):
            password = None
            filename = parts[0]
            start_line = int(parts[1])
        elif len(parts) in {2, 3}:
            password, filename = parts[0], parts[1]
            start_line = 1
            if len(parts) == 3:
                try:
                    start_line = int(parts[2])
                except ValueError:
                    return f"Usage: {self.settings.command_prefix}cat [password] <filename> [N]"
        else:
            return f"Usage: {self.settings.command_prefix}cat [password] <filename> [N]"
        if start_line < 1:
            return f"Usage: {self.settings.command_prefix}cat [password] <filename> [N]"

        access_error = self._verify_command_password(packet, password)
        if access_error is not None:
            return access_error

        file_path = self._resolve_command_file(filename)
        if file_path is None or not file_path.is_file():
            return "File not found."

        return self._read_command_file(file_path, start_line)

    def _verify_command_password(self, packet, password: Optional[str]) -> Optional[str]:
        if not self.settings.command_read_password_hash:
            return "Read access is not configured."
        if password is None:
            if self._has_recent_command_auth(packet):
                return None
            return "Access denied."
        if not verify_read_password(password, self.settings.command_read_password_hash):
            return "Access denied."
        self._remember_command_auth(packet)
        return None

    def _list_command_files(self) -> List[str]:
        if not _COMMAND_FILES_DIR.exists():
            return []

        return sorted(
            child.name
            for child in _COMMAND_FILES_DIR.iterdir()
            if child.is_file() and not child.name.startswith(".")
        )

    def _resolve_command_file(self, filename: str) -> Optional[Path]:
        if (
            not filename
            or filename.startswith(".")
            or Path(filename).name != filename
        ):
            return None
        return _COMMAND_FILES_DIR / filename

    def _read_command_file(self, file_path: Path, start_line: int) -> str:
        lines = file_path.read_text(encoding="utf-8").splitlines()
        if not lines:
            return "File is empty."

        start_index = start_line - 1
        if start_index >= len(lines):
            return "No more lines."
        return self._fit_lines_to_payload(
            lines[start_index:],
            empty_message="File is empty.",
        )

    def _fit_lines_to_payload(self, lines: List[str], empty_message: str) -> str:
        reply_lines: List[str] = []
        for line in lines:
            candidate = line if not reply_lines else "\n".join([*reply_lines, line])
            if len(candidate.encode("utf-8")) <= _MESHTASTIC_TEXT_PAYLOAD_LIMIT:
                reply_lines.append(line)
                continue

            if not reply_lines:
                reply_lines.append(
                    self._truncate_utf8(
                        line,
                        _MESHTASTIC_TEXT_PAYLOAD_LIMIT,
                    )
                )
            break

        return "\n".join(reply_lines) if reply_lines else empty_message

    def _read_saved_messages(self, skip_count: int) -> str:
        db_path = Path(self.settings.message_db_file)
        if not db_path.exists():
            return "No saved messages."

        with closing(sqlite3.connect(db_path)) as connection:
            rows = connection.execute(
                """
                SELECT sender_short, sender_full, text, receive_time
                FROM messages
                ORDER BY receive_time DESC
                LIMIT -1 OFFSET ?
                """,
                (skip_count,),
            ).fetchall()

        if not rows:
            return "No saved messages."

        reply_lines: List[str] = []
        for row in rows:
            line = self._format_saved_message_line(*row)
            candidate = line if not reply_lines else "\n".join([*reply_lines, line])
            if len(candidate.encode("utf-8")) <= _MESHTASTIC_TEXT_PAYLOAD_LIMIT:
                reply_lines.append(line)
                continue

            if not reply_lines:
                reply_lines.append(
                    self._truncate_utf8(
                        line,
                        _MESHTASTIC_TEXT_PAYLOAD_LIMIT,
                    )
                )
            break

        return "\n".join(reply_lines) if reply_lines else "No saved messages."

    def _format_saved_message_line(
        self,
        sender_short: str,
        sender_full: str,
        text: str,
        receive_time: str,
    ) -> str:
        timestamp = receive_time
        try:
            parsed_time = datetime.fromisoformat(receive_time)
            timestamp = parsed_time.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%MZ")
        except ValueError:
            pass

        display_name = sender_short or sender_full or "unknown"
        single_line_text = " ".join(text.split())
        return f"{timestamp} {display_name}: {single_line_text}"

    def _truncate_utf8(self, text: str, limit: int) -> str:
        if len(text.encode("utf-8")) <= limit:
            return text

        ellipsis = "..."
        available = limit - len(ellipsis.encode("utf-8"))
        truncated = ""
        for character in text:
            candidate = truncated + character
            if len(candidate.encode("utf-8")) > available:
                break
            truncated = candidate
        return truncated + ellipsis

    def _looks_like_line_number(self, value: str) -> bool:
        try:
            return int(value) >= 1
        except ValueError:
            return False

    def _is_sensitive_command_list_line(self, line: str) -> bool:
        stripped_line = line.strip()
        return any(
            stripped_line.startswith(f"{self.settings.command_prefix}{command}")
            for command in ("read", "ls", "cat")
        )

    def _remember_command_auth(self, packet) -> None:
        session_key = self._command_session_key(packet)
        if session_key is None:
            return
        self._command_password_sessions[session_key] = time.monotonic()

    def _has_recent_command_auth(self, packet) -> bool:
        session_key = self._command_session_key(packet)
        if session_key is None:
            return False

        authenticated_at = self._command_password_sessions.get(session_key)
        if authenticated_at is None:
            return False

        session_seconds = self.settings.command_password_session_seconds
        if session_seconds == 0:
            self._command_password_sessions.pop(session_key, None)
            return False
        if time.monotonic() - authenticated_at > session_seconds:
            self._command_password_sessions.pop(session_key, None)
            return False
        return True

    def _command_session_key(self, packet) -> Optional[str]:
        sender_id = packet.get("fromId")
        if sender_id:
            return str(sender_id)

        sender_num = packet.get("from")
        if sender_num is None:
            return None
        return str(sender_num)

    def _is_direct_message(self, packet) -> bool:
        return packet.get("toId") != BROADCAST_ADDR and packet.get("to") != BROADCAST_NUM

    def _match_command(self, message_text: str):
        if not message_text:
            return None

        match = self._COMMAND_PATTERN.match(message_text)
        if match is None or match.group("prefix") != self.settings.command_prefix:
            return None
        return match

    def _build_interface(self):
        if self.settings.transport == Transport.SERIAL:
            serial_interface = import_module("meshtastic.serial_interface")
            kwargs = {}
            if self.settings.serial_port is not None:
                kwargs["devPath"] = self.settings.serial_port
            _add_timeout_if_supported(
                serial_interface.SerialInterface,
                kwargs,
                self.settings.connect_timeout_seconds,
            )
            return serial_interface.SerialInterface(**kwargs)

        tcp_interface = import_module("meshtastic.tcp_interface")
        kwargs = {"hostname": self.settings.host, "portNumber": self.settings.port}
        _add_timeout_if_supported(
            tcp_interface.TCPInterface,
            kwargs,
            self.settings.connect_timeout_seconds,
        )
        return tcp_interface.TCPInterface(**kwargs)

    def _log_connection_target(self) -> None:
        if self.settings.transport == Transport.SERIAL:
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
