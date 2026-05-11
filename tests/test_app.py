from __future__ import annotations

from contextlib import closing
import tempfile
import types
import unittest
from pathlib import Path
import sqlite3
from unittest.mock import Mock, patch

from meshsecretary.app import MeshSecretaryApp
from meshsecretary.config import Settings
from meshsecretary.security import hash_read_password

DEFAULT_COMMAND_LIST = (
    "*echo <message>\n"
    "*intro [name]\n"
    "*cmd\n"
    "*read [password] <N>\n"
    "*ls [password]\n"
    "*cat [password] <filename> [N]"
)


class BuildInterfaceTests(unittest.TestCase):
    def test_builds_tcp_interface_from_settings(self) -> None:
        settings = Settings(
            transport="tcp",
            host="meshtastic.local",
            port=4403,
            serial_port=None,
            connect_timeout_seconds=30,
            log_file=Path("messages.log"),
            message_db_file=Path("messages.db"),
            reply_message="Roger that.",
            command_prefix="*",
            command_echo_reply="{message}",
            command_intro_reply_with_name="Hello, {name}! Nice to meet you",
            command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
            command_list_reply=DEFAULT_COMMAND_LIST,
            command_read_password_hash="",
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
            message_db_file=Path("messages.db"),
            reply_message="Roger that.",
            command_prefix="*",
            command_echo_reply="{message}",
            command_intro_reply_with_name="Hello, {name}! Nice to meet you",
            command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
            command_list_reply=DEFAULT_COMMAND_LIST,
            command_read_password_hash="",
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
            message_db_file=Path("messages.db"),
            reply_message="Roger that.",
            command_prefix="*",
            command_echo_reply="{message}",
            command_intro_reply_with_name="Hello, {name}! Nice to meet you",
            command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
            command_list_reply=DEFAULT_COMMAND_LIST,
            command_read_password_hash="",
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
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="{long_name}({short_name}) Got it. I'll pass it to my human.",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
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

            with closing(sqlite3.connect(settings.message_db_file)) as connection:
                rows = connection.execute(
                    "SELECT sender_short, sender_full, text FROM messages"
                ).fetchall()

            self.assertEqual(rows, [("shrt", "LongName", "hello")])
            self.assertFalse(settings.log_file.exists())

    def test_direct_message_replies_to_sender_when_not_broadcast(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="{long_name}/{short_name}",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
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

    def test_echo_command_replies_immediately_with_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "*echo hello mesh"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "hello mesh",
                destinationId="^all",
                channelIndex=2,
            )
            self.assertTrue(settings.log_file.exists())
            self.assertFalse(settings.message_db_file.exists())

    def test_intro_command_uses_name_when_provided(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "*intro Ada"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "Hello, Ada! Nice to meet you",
                destinationId="^all",
                channelIndex=2,
            )

    def test_intro_command_prompts_for_name_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "*intro"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                destinationId="^all",
                channelIndex=2,
            )

    def test_cmd_command_lists_available_commands_in_direct_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash="",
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
                "decoded": {"text": "*cmd"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                DEFAULT_COMMAND_LIST,
                destinationId="!sender",
                channelIndex=1,
            )

    def test_cmd_command_hides_password_commands_on_broadcast_channel(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "*cmd"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "*echo <message>\n*intro [name]\n*cmd",
                destinationId="^all",
                channelIndex=2,
            )

    def test_ls_command_returns_non_hidden_files_in_direct_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "alpha.txt").write_text("alpha\n", encoding="utf-8")
            (command_dir / "beta.log").write_text("beta\n", encoding="utf-8")
            (command_dir / ".hidden").write_text("hidden\n", encoding="utf-8")
            (command_dir / "nested").mkdir()

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls secret-pass"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "alpha.txt\nbeta.log",
                destinationId="!sender",
                channelIndex=1,
            )

    def test_ls_command_rejects_extra_path_argument(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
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
                "decoded": {"text": "*ls secret-pass ../../home/me/my_secret_file.txt"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "Usage: *ls [password]",
                destinationId="!sender",
                channelIndex=1,
            )

    def test_commands_can_reuse_recent_password_in_same_direct_message_chat(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                command_password_session_seconds=1200,
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "notes.txt").write_text("line 1\nline 2\n", encoding="utf-8")
            with closing(sqlite3.connect(settings.message_db_file)) as connection:
                connection.execute(
                    """
                    CREATE TABLE messages (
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
                    ("ada", "Ada Lovelace", "hello", "2026-05-11T10:00:00+00:00"),
                )
                connection.commit()

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            ls_packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls secret-pass"},
            }
            cat_packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*cat notes.txt 2"},
            }
            read_packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*read 0"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                with patch(
                    "meshsecretary.app.time.monotonic",
                    side_effect=[100.0, 200.0, 200.0, 300.0, 300.0],
                ):
                    app.on_text_message(ls_packet, interface)
                    app.on_text_message(cat_packet, interface)
                    app.on_text_message(read_packet, interface)

            self.assertEqual(
                interface.sendText.call_args_list,
                [
                    unittest.mock.call(
                        "notes.txt",
                        destinationId="!sender",
                        channelIndex=1,
                    ),
                    unittest.mock.call(
                        "line 2",
                        destinationId="!sender",
                        channelIndex=1,
                    ),
                    unittest.mock.call(
                        "2026-05-11 10:00Z ada: hello",
                        destinationId="!sender",
                        channelIndex=1,
                    ),
                ],
            )

    def test_recent_password_expires_using_configured_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                command_password_session_seconds=60,
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "alpha.txt").write_text("alpha\n", encoding="utf-8")

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            first_packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls secret-pass"},
            }
            expired_packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                with patch("meshsecretary.app.time.monotonic", side_effect=[100.0, 161.0]):
                    app.on_text_message(first_packet, interface)
                    app.on_text_message(expired_packet, interface)

            self.assertEqual(
                interface.sendText.call_args_list,
                [
                    unittest.mock.call(
                        "alpha.txt",
                        destinationId="!sender",
                        channelIndex=1,
                    ),
                    unittest.mock.call(
                        "Usage: *ls [password]",
                        destinationId="!sender",
                        channelIndex=1,
                    ),
                ],
            )

    def test_recent_password_does_not_apply_to_other_direct_message_chat(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                command_password_session_seconds=1200,
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "alpha.txt").write_text("alpha\n", encoding="utf-8")

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            first_packet = {
                "fromId": "!sender-one",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls secret-pass"},
            }
            other_sender_packet = {
                "fromId": "!sender-two",
                "from": 124,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*ls"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                with patch("meshsecretary.app.time.monotonic", side_effect=[100.0, 200.0]):
                    app.on_text_message(first_packet, interface)
                    app.on_text_message(other_sender_packet, interface)

            self.assertEqual(
                interface.sendText.call_args_list,
                [
                    unittest.mock.call(
                        "alpha.txt",
                        destinationId="!sender-one",
                        channelIndex=1,
                    ),
                    unittest.mock.call(
                        "Usage: *ls [password]",
                        destinationId="!sender-two",
                        channelIndex=1,
                    ),
                ],
            )

    def test_cat_command_returns_file_contents_from_requested_line(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "notes.txt").write_text(
                "line 1\nline 2\nline 3\n",
                encoding="utf-8",
            )

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*cat secret-pass notes.txt 2"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "line 2\nline 3",
                destinationId="!sender",
                channelIndex=1,
            )

    def test_cat_command_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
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
                "decoded": {"text": "*cat secret-pass ../secrets.txt"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "File not found.",
                destinationId="!sender",
                channelIndex=1,
            )

    def test_cat_command_truncates_to_meshtastic_payload_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            command_dir = Path(temp_dir) / "command-files"
            command_dir.mkdir()
            (command_dir / "large.txt").write_text("x" * 400, encoding="utf-8")

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*cat secret-pass large.txt"},
            }

            with patch("meshsecretary.app._COMMAND_FILES_DIR", command_dir):
                app.on_text_message(packet, interface)

            interface.sendText.assert_called_once()
            reply_text = interface.sendText.call_args.args[0]
            self.assertLessEqual(len(reply_text.encode("utf-8")), 233)
            self.assertTrue(reply_text.endswith("..."))

    def test_read_command_returns_recent_saved_messages_in_direct_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            with closing(sqlite3.connect(settings.message_db_file)) as connection:
                connection.execute(
                    """
                    CREATE TABLE messages (
                        sender_short TEXT NOT NULL,
                        sender_full TEXT NOT NULL,
                        text TEXT NOT NULL,
                        receive_time TEXT NOT NULL
                    )
                    """
                )
                connection.executemany(
                    """
                    INSERT INTO messages (
                        sender_short,
                        sender_full,
                        text,
                        receive_time
                    ) VALUES (?, ?, ?, ?)
                    """,
                    [
                        ("ada", "Ada Lovelace", "third", "2026-05-11T10:00:00+00:00"),
                        ("bob", "Bob", "second", "2026-05-11T09:00:00+00:00"),
                        ("cy", "Cy", "first", "2026-05-11T08:00:00+00:00"),
                    ],
                )
                connection.commit()

            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "!secretary",
                "to": 456,
                "channelIndex": 1,
                "decoded": {"text": "*read secret-pass 1"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_called_once_with(
                "2026-05-11 09:00Z bob: second\n2026-05-11 08:00Z cy: first",
                destinationId="!sender",
                channelIndex=1,
            )
            self.assertTrue(settings.log_file.exists())

    def test_read_command_is_ignored_on_broadcast_channel(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings(
                transport="tcp",
                host="meshtastic.local",
                port=4403,
                serial_port=None,
                connect_timeout_seconds=30,
                log_file=Path(temp_dir) / "messages.log",
                message_db_file=Path(temp_dir) / "messages.db",
                reply_message="fallback",
                command_prefix="*",
                command_echo_reply="{message}",
                command_intro_reply_with_name="Hello, {name}! Nice to meet you",
                command_intro_reply_without_name="Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
                command_list_reply=DEFAULT_COMMAND_LIST,
                command_read_password_hash=hash_read_password("secret-pass"),
                poll_interval_seconds=1.0,
                log_level="INFO",
            )
            app = MeshSecretaryApp(settings)
            interface = types.SimpleNamespace(sendText=Mock())
            packet = {
                "fromId": "!sender",
                "from": 123,
                "toId": "^all",
                "to": 0xFFFFFFFF,
                "channel": 2,
                "decoded": {"text": "*read secret-pass 0"},
            }

            app.on_text_message(packet, interface)

            interface.sendText.assert_not_called()
            self.assertTrue(settings.log_file.exists())
            self.assertFalse(settings.message_db_file.exists())


if __name__ == "__main__":
    unittest.main()
