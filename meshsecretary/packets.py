from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple, Union


Packet = Dict[str, Any]
PacketAddress = Optional[Union[str, int]]

BROADCAST_ADDR = "^all"
BROADCAST_NUM = 0xFFFFFFFF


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


def sender_destination(packet: Packet) -> PacketAddress:
    return packet.get("fromId") or packet.get("from")


def reply_destination(packet: Packet) -> PacketAddress:
    if packet.get("toId") == BROADCAST_ADDR or packet.get("to") == BROADCAST_NUM:
        return BROADCAST_ADDR
    return sender_destination(packet)


def reply_channel(packet: Packet) -> int:
    channel = packet.get("channel", packet.get("channelIndex", 0))
    try:
        return int(channel)
    except (TypeError, ValueError):
        return 0


def sender_names(packet: Packet, interface: Any) -> Tuple[str, str]:
    user = packet.get("user")
    if not isinstance(user, dict):
        user = _lookup_sender_user(packet, interface)

    fallback_name = str(packet.get("fromId") or packet.get("from") or "unknown")
    if not isinstance(user, dict):
        return fallback_name, fallback_name

    long_name = user.get("longName") or fallback_name
    short_name = user.get("shortName") or fallback_name
    return str(long_name), str(short_name)


def packet_from_local_node(packet: Packet, local_node_num: Optional[int]) -> bool:
    if local_node_num is None:
        return False
    return packet.get("from") == local_node_num


def format_log_line(packet: Packet, text: str, now: Optional[datetime] = None) -> str:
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


def _lookup_sender_user(packet: Packet, interface: Any) -> Optional[Dict[str, Any]]:
    sender_id = packet.get("fromId")
    sender_num = packet.get("from")

    for collection_name, key in (("nodes", sender_id), ("nodesByNum", sender_num)):
        if key is None:
            continue

        collection = getattr(interface, collection_name, None)
        if collection is None or not hasattr(collection, "get"):
            continue

        node = collection.get(key)
        if not isinstance(node, dict):
            continue

        user = node.get("user")
        if isinstance(user, dict):
            return user

    return None
