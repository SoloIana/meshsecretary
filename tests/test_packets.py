from __future__ import annotations

from datetime import datetime, timezone
import unittest

from meshsecretary.packets import (
    extract_text,
    format_log_line,
    packet_from_local_node,
    sender_destination,
)


class PacketHelpersTests(unittest.TestCase):
    def test_extract_text_uses_decoded_text_when_present(self) -> None:
        packet = {"decoded": {"text": "hello", "payload": b"ignored"}}
        self.assertEqual(extract_text(packet), "hello")

    def test_extract_text_decodes_payload_when_text_missing(self) -> None:
        packet = {"decoded": {"payload": "hi".encode("utf-8")}}
        self.assertEqual(extract_text(packet), "hi")

    def test_format_log_line_includes_expected_fields(self) -> None:
        packet = {
            "fromId": "!sender",
            "from": 123,
            "toId": "!secretary",
            "channel": 0,
        }
        line = format_log_line(
            packet,
            "hello",
            now=datetime(2026, 5, 5, 10, 30, tzinfo=timezone.utc),
        )

        self.assertIn("2026-05-05T10:30:00+00:00", line)
        self.assertIn("from_id=!sender", line)
        self.assertIn("from_num=123", line)
        self.assertIn('text="hello"', line)

    def test_sender_destination_prefers_string_sender_id(self) -> None:
        packet = {"fromId": "!sender", "from": 123}
        self.assertEqual(sender_destination(packet), "!sender")

    def test_local_packet_detection_uses_local_node_number(self) -> None:
        packet = {"from": 123}
        self.assertTrue(packet_from_local_node(packet, 123))
        self.assertFalse(packet_from_local_node(packet, 456))


if __name__ == "__main__":
    unittest.main()
