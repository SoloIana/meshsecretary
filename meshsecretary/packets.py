from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any


Packet = dict[str, Any]


def extract_text(packet: Packet) -> str:
    decoded = packet.get("decoded", {})
    text = decoded.get("text")
    if isinstance(text, str):
        return text

    payload = decoded.get("payload")
    if isinstance(payload, bytes):
        return payload.decode("utf-8", errors="replace")
    if payload is None:
        return ""
    return str(payload)


def sender_destination(packet: Packet) -> Any:
    return packet.get("fromId") or packet.get("from")


def packet_from_local_node(packet: Packet, local_node_num: int | None) -> bool:
    if local_node_num is None:
        return False
    return packet.get("from") == local_node_num


def format_log_line(packet: Packet, text: str, now: datetime | None = None) -> str:
    timestamp = (now or datetime.now(timezone.utc)).isoformat()
    sender_id = packet.get("fromId", "unknown")
    sender_num = packet.get("from", "unknown")
    recipient_id = packet.get("toId", "unknown")
    channel = packet.get("channel", packet.get("channelIndex", "unknown"))
    clean_text = json.dumps(text, ensure_ascii=True)
    return (
        f"{timestamp} | from_id={sender_id} | from_num={sender_num} | "
        f"to_id={recipient_id} | channel={channel} | text={clean_text}"
    )
