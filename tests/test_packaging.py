from __future__ import annotations

import unittest
from pathlib import Path


class UbuntuPackagingTests(unittest.TestCase):
    def test_systemd_unit_allows_access_to_usb_serial_devices(self) -> None:
        service_path = (
            Path(__file__).resolve().parents[1]
            / "packaging"
            / "ubuntu"
            / "rootfs"
            / "lib"
            / "systemd"
            / "system"
            / "meshsecretary.service"
        )

        service_text = service_path.read_text(encoding="utf-8")

        self.assertIn("DynamicUser=yes", service_text)
        self.assertIn("SupplementaryGroups=dialout", service_text)


if __name__ == "__main__":
    unittest.main()
