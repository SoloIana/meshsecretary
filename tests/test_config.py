from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from meshsecretary.config import load_settings


class LoadSettingsTests(unittest.TestCase):
    def test_loads_values_from_ini_file(self) -> None:
        config_text = """
[meshtastic]
host = test.local
port = 4404
connect_timeout_seconds = 45

[secretary]
log_file = logs/inbox.log
reply_message = Roger that.
poll_interval_seconds = 2.5
log_level = debug
""".strip()

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "config.ini"
            config_path.write_text(config_text, encoding="utf-8")

            settings = load_settings(config_path)

        self.assertEqual(settings.host, "test.local")
        self.assertEqual(settings.port, 4404)
        self.assertEqual(settings.connect_timeout_seconds, 45)
        self.assertEqual(settings.log_file, Path("logs/inbox.log"))
        self.assertEqual(settings.reply_message, "Roger that.")
        self.assertEqual(settings.poll_interval_seconds, 2.5)
        self.assertEqual(settings.log_level, "DEBUG")


if __name__ == "__main__":
    unittest.main()

