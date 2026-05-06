from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from meshsecretary.app import MeshSecretaryApp
from meshsecretary.config import Settings


class BuildInterfaceTests(unittest.TestCase):
    def test_builds_tcp_interface_from_settings(self) -> None:
        settings = Settings(
            transport="tcp",
            host="meshtastic.local",
            port=4403,
            serial_port=None,
            connect_timeout_seconds=30,
            log_file=Path("messages.log"),
            reply_message="Roger that.",
            poll_interval_seconds=1.0,
            log_level="INFO",
        )
        tcp_constructor_calls: list[dict[str, object]] = []

        def tcp_constructor(**kwargs):
            tcp_constructor_calls.append(kwargs)
            return object()

        def fake_import(name: str):
            if name == "meshtastic.tcp_interface":
                return types.SimpleNamespace(TCPInterface=tcp_constructor)
            raise AssertionError(f"Unexpected import: {name}")

        app = MeshSecretaryApp(settings)

        with patch("meshsecretary.app.import_module", side_effect=fake_import):
            app._build_interface()

        self.assertEqual(
            tcp_constructor_calls,
            [
                {
                    "hostname": "meshtastic.local",
                    "portNumber": 4403,
                    "timeout": 30,
                }
            ],
        )

    def test_builds_serial_interface_with_explicit_device(self) -> None:
        settings = Settings(
            transport="serial",
            host="",
            port=4403,
            serial_port="/dev/ttyUSB0",
            connect_timeout_seconds=30,
            log_file=Path("messages.log"),
            reply_message="Roger that.",
            poll_interval_seconds=1.0,
            log_level="INFO",
        )
        serial_constructor_calls: list[dict[str, object]] = []

        def serial_constructor(**kwargs):
            serial_constructor_calls.append(kwargs)
            return object()

        def fake_import(name: str):
            if name == "meshtastic.serial_interface":
                return types.SimpleNamespace(SerialInterface=serial_constructor)
            raise AssertionError(f"Unexpected import: {name}")

        app = MeshSecretaryApp(settings)

        with patch("meshsecretary.app.import_module", side_effect=fake_import):
            app._build_interface()

        self.assertEqual(
            serial_constructor_calls,
            [{"devPath": "/dev/ttyUSB0", "timeout": 30}],
        )

    def test_builds_serial_interface_with_auto_discovery(self) -> None:
        settings = Settings(
            transport="serial",
            host="",
            port=4403,
            serial_port=None,
            connect_timeout_seconds=30,
            log_file=Path("messages.log"),
            reply_message="Roger that.",
            poll_interval_seconds=1.0,
            log_level="INFO",
        )
        serial_constructor_calls: list[dict[str, object]] = []

        def serial_constructor(**kwargs):
            serial_constructor_calls.append(kwargs)
            return object()

        def fake_import(name: str):
            if name == "meshtastic.serial_interface":
                return types.SimpleNamespace(SerialInterface=serial_constructor)
            raise AssertionError(f"Unexpected import: {name}")

        app = MeshSecretaryApp(settings)

        with patch("meshsecretary.app.import_module", side_effect=fake_import):
            app._build_interface()

        self.assertEqual(serial_constructor_calls, [{"timeout": 30}])


class OnTextMessageTests(unittest.TestCase):
    def test_replies_on_same_channel_with_formatted_sender_names(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                reply_message="{long_name}({short_name}) Got it. I'll pass it to my human.",
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(
                sendText=Mock(),
                nodes={
                    "!sender": {
                        "user": {
                            "longName": "LongName",
                            "shortName": "shrt",
                        }
                    }
                },
                nodesByNum={},
            )
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "hello"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "LongName(shrt) Got it. I'll pass it to my human.",
                destinationId="^all",
                channelIndex=2,
            )

    def test_direct_message_replies_to_sender_when_not_broadcast(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                reply_message="{long_name}/{short_name}",
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "hello"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "!sender/!sender",
                destinationId="!sender",
                channelIndex=1,
            )


if __name__ == "__main__":
    unittest.main()
