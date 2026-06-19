from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class Transport(str, Enum):
    TCP = "tcp"
    SERIAL = "serial"


@dataclass(frozen=True)
class Settings:
    transport: Transport
    host: str
    port: int
    serial_port: Optional[str]
    connect_timeout_seconds: int
    log_file: Path
    message_db_file: Path
    reply_message: str
    command_prefix: str
    command_echo_reply: str
    command_intro_reply_with_name: str
    command_intro_reply_without_name: str
    command_list_reply: str
    command_read_password_hash: str
    poll_interval_seconds: float
    log_level: str
    command_password_session_seconds: int = 1200


def load_settings(config_path: Path) -> Settings:
    parser = ConfigParser()

    if not parser.read(config_path):
        raise FileNotFoundError(f"Could not read config file: {config_path}")

    transport = _load_transport(parser)
    host = parser.get("meshtastic", "host", fallback="meshtastic.local").strip()
    port = parser.getint("meshtastic", "port", fallback=4403)
    serial_port_value = parser.get("meshtastic", "serial_port", fallback="").strip()
    connect_timeout_seconds = parser.getint(
        "meshtastic",
        "connect_timeout_seconds",
        fallback=30,
    )
    log_file_value = parser.get("secretary", "log_file", fallback="messages.log").strip()
    message_db_file_value = parser.get(
        "secretary",
        "message_db_file",
        fallback="messages.db",
    ).strip()
    reply_message = parser.get(
        "secretary",
        "reply_message",
        fallback="{long_name}({short_name}) Got it. I'll pass it to my human.",
    ).strip()
    command_prefix = parser.get("commands", "prefix", fallback="*").strip()
    command_echo_reply = parser.get("commands", "echo_reply", fallback="{message}").strip()
    command_intro_reply_with_name = parser.get(
        "commands",
        "intro_reply_with_name",
        fallback="Hello, {name}! Nice to meet you",
    ).strip()
    command_intro_reply_without_name = parser.get(
        "commands",
        "intro_reply_without_name",
        fallback="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
    ).strip()
    command_list_reply = parser.get(
        "commands",
        "list_reply",
        fallback="*echo <message>\n*intro [name]\n*cmd\n*read [password] <N>\n*ls [password]\n*cat [password] <filename> [N]",
    ).strip()
    command_read_password_hash = parser.get(
        "commands",
        "read_password_hash",
        fallback="",
    ).strip()
    command_password_session_seconds = parser.getint(
        "commands",
        "password_session_seconds",
        fallback=1200,
    )
    poll_interval_seconds = parser.getfloat(
        "secretary",
        "poll_interval_seconds",
        fallback=1.0,
    )
    log_level = parser.get("secretary", "log_level", fallback="INFO").strip().upper()

    if not log_file_value:
        raise ValueError("secretary.log_file must not be empty")
    if not message_db_file_value:
        raise ValueError("secretary.message_db_file must not be empty")
    if not reply_message:
        raise ValueError("secretary.reply_message must not be empty")
    if not command_prefix:
        raise ValueError("commands.prefix must not be empty")
    if not command_echo_reply:
        raise ValueError("commands.echo_reply must not be empty")
    if not command_intro_reply_with_name:
        raise ValueError("commands.intro_reply_with_name must not be empty")
    if not command_intro_reply_without_name:
        raise ValueError("commands.intro_reply_without_name must not be empty")
    if not command_list_reply:
        raise ValueError("commands.list_reply must not be empty")
    if command_password_session_seconds < 0:
        raise ValueError("commands.password_session_seconds must be zero or positive")
    if transport is Transport.TCP and not host:
        raise ValueError("meshtastic.host must not be empty for tcp transport")
    if port <= 0:
        raise ValueError("meshtastic.port must be a positive integer")
    if connect_timeout_seconds <= 0:
        raise ValueError("meshtastic.connect_timeout_seconds must be positive")
    if poll_interval_seconds <= 0:
        raise ValueError("secretary.poll_interval_seconds must be positive")

    return Settings(
        transport=transport,
        host=host,
        port=port,
        serial_port=serial_port_value or None,
        connect_timeout_seconds=connect_timeout_seconds,
        log_file=Path(log_file_value),
        message_db_file=Path(message_db_file_value),
        reply_message=reply_message,
        command_prefix=command_prefix,
        command_echo_reply=command_echo_reply,
        command_intro_reply_with_name=command_intro_reply_with_name,
        command_intro_reply_without_name=command_intro_reply_without_name,
        command_list_reply=command_list_reply,
        command_read_password_hash=command_read_password_hash,
        command_password_session_seconds=command_password_session_seconds,
        poll_interval_seconds=poll_interval_seconds,
        log_level=log_level,
    )


def _load_transport(parser: ConfigParser) -> Transport:
    raw_transport = parser.get("meshtastic", "transport", fallback="tcp").strip().lower()
    try:
        return Transport(raw_transport)
    except ValueError as exc:
        raise ValueError("meshtastic.transport must be either 'tcp' or 'serial'") from exc
