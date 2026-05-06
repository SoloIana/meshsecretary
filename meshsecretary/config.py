from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    connect_timeout_seconds: int
    log_file: Path
    reply_message: str
    poll_interval_seconds: float
    log_level: str


def load_settings(config_path: Path) -> Settings:
    parser = ConfigParser()

    if not parser.read(config_path):
        raise FileNotFoundError(f"Could not read config file: {config_path}")

    host = parser.get("meshtastic", "host", fallback="meshtastic.local").strip()
    port = parser.getint("meshtastic", "port", fallback=4403)
    connect_timeout_seconds = parser.getint(
        "meshtastic",
        "connect_timeout_seconds",
        fallback=30,
    )
    log_file_value = parser.get("secretary", "log_file", fallback="messages.log").strip()
    reply_message = parser.get(
        "secretary",
        "reply_message",
        fallback="Got it. I'll pass it to my human.",
    ).strip()
    poll_interval_seconds = parser.getfloat(
        "secretary",
        "poll_interval_seconds",
        fallback=1.0,
    )
    log_level = parser.get("secretary", "log_level", fallback="INFO").strip().upper()

    if not host:
        raise ValueError("meshtastic.host must not be empty")
    if not log_file_value:
        raise ValueError("secretary.log_file must not be empty")
    if not reply_message:
        raise ValueError("secretary.reply_message must not be empty")
    if port <= 0:
        raise ValueError("meshtastic.port must be a positive integer")
    if connect_timeout_seconds <= 0:
        raise ValueError("meshtastic.connect_timeout_seconds must be positive")
    if poll_interval_seconds <= 0:
        raise ValueError("secretary.poll_interval_seconds must be positive")

    return Settings(
        host=host,
        port=port,
        connect_timeout_seconds=connect_timeout_seconds,
        log_file=Path(log_file_value),
        reply_message=reply_message,
        poll_interval_seconds=poll_interval_seconds,
        log_level=log_level,
    )

