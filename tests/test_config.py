from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from meshsecretary.config import load_settings


class LoadSettingsTests(unittest.TestCase):
    def test_loads_values_from_ini_file(self) -> None:
        config_text = """
[meshtastic]
transport = serial
host = test.local
port = 4404
serial_port = /dev/ttyUSB0
connect_timeout_seconds = 45

[secretary]
log_file = logs/inbox.log
message_db_file = logs/inbox.db
reply_message = Roger that.
poll_interval_seconds = 2.5
log_level = debug

[commands]
prefix = *
echo_reply = {message}
intro_reply_with_name = Hello, {name}! Nice to meet you
intro_reply_without_name = Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].
list_reply = *echo <message>
    *intro [name]
    *cmd
    *read [password] <N>
    *ls [password]
    *cat [password] <filename> [N]
read_password_hash = pbkdf2_sha256$200000$deadbeef$feedface
password_session_seconds = 900
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            settings = load_settings(config_path)

        self.assertEqual(settings.transport, "serial")
        self.assertEqual(settings.host, "test.local")
        self.assertEqual(settings.port, 4404)
        self.assertEqual(settings.serial_port, "/dev/ttyUSB0")
        self.assertEqual(settings.connect_timeout_seconds, 45)
        self.assertEqual(settings.log_file, Path("logs/inbox.log"))
        self.assertEqual(settings.message_db_file, Path("logs/inbox.db"))
        self.assertEqual(settings.reply_message, "Roger that.")
        self.assertEqual(settings.command_prefix, "*")
        self.assertEqual(settings.command_echo_reply, "{message}")
        self.assertEqual(settings.command_intro_reply_with_name, "Hello, {name}! Nice to meet you")
        self.assertEqual(
            settings.command_intro_reply_without_name,
            "Hello! I'm meshsecretary, what is your name? Please reply with *intro [name].",
        )
        self.assertEqual(
            settings.command_list_reply,
            "*echo <message>\n*intro [name]\n*cmd\n*read [password] <N>\n*ls [password]\n*cat [password] <filename> [N]",
        )
        self.assertEqual(
            settings.command_read_password_hash,
            "pbkdf2_sha256$200000$deadbeef$feedface",
        )
        self.assertEqual(settings.command_password_session_seconds, 900)
        self.assertEqual(settings.poll_interval_seconds, 2.5)
        self.assertEqual(settings.log_level, "DEBUG")

    def test_defaults_to_tcp_without_serial_port(self) -> None:
        config_text = """
[meshtastic]
host = meshtastic.local

[secretary]
log_file = messages.log
reply_message = Roger that.
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            settings = load_settings(config_path)

        self.assertEqual(settings.transport, "tcp")
        self.assertIsNone(settings.serial_port)
        self.assertEqual(settings.message_db_file, Path("messages.db"))
        self.assertEqual(settings.command_read_password_hash, "")
        self.assertEqual(settings.command_password_session_seconds, 1200)

    def test_reply_message_keeps_python_format_placeholders(self) -> None:
        config_text = """
[meshtastic]
host = meshtastic.local

[secretary]
log_file = messages.log
reply_message = {long_name}({short_name}) Roger that.
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            settings = load_settings(config_path)

        self.assertEqual(
            settings.reply_message,
            "{long_name}({short_name}) Roger that.",
        )

    def test_rejects_unknown_transport(self) -> None:
        config_text = """
[meshtastic]
transport = radio

[secretary]
log_file = messages.log
reply_message = Roger that.
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "meshtastic.transport"):
                load_settings(config_path)

    def test_serial_transport_allows_blank_host(self) -> None:
        config_text = """
[meshtastic]
transport = serial
host =
serial_port =

[secretary]
log_file = messages.log
reply_message = Roger that.
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            settings = load_settings(config_path)

        self.assertEqual(settings.transport, "serial")
        self.assertEqual(settings.host, "")
        self.assertIsNone(settings.serial_port)

    def test_tcp_transport_requires_host(self) -> None:
        config_text = """
[meshtastic]
transport = tcp
host =

[secretary]
log_file = messages.log
reply_message = Roger that.
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "meshtastic.host"):
                load_settings(config_path)

    def test_rejects_negative_password_session_seconds(self) -> None:
        config_text = """
[meshtastic]
host = meshtastic.local

[secretary]
log_file = messages.log
reply_message = Roger that.

[commands]
password_session_seconds = -1
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "commands.password_session_seconds"):
                load_settings(config_path)


if __name__ == "__main__":
    unittest.main()
