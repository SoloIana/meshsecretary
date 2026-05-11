from __future__ import annotations

import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path


def load_build_deb_module():
    module_path = (
        Path(__file__).resolve().parents[1]
        / "packaging"
        / "ubuntu"
        / "build_deb.py"
    )
    spec = importlib.util.spec_from_file_location("meshsecretary_build_deb", module_path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_ar_members(archive_path: Path) -> dict[str, bytes]:
    payload = archive_path.read_bytes()
    members: dict[str, bytes] = {}
    offset = 8

    while offset < len(payload):
        header = payload[offset : offset + 60]
        name = header[:16].decode("ascii").strip().rstrip("/")
        size = int(header[48:58].decode("ascii").strip())
        data_start = offset + 60
        data_end = data_start + size
        members[name] = payload[data_start:data_end]
        offset = data_end + (size % 2)

    return members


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

    def test_packaged_config_exposes_read_password_hash_setting(self) -> None:
        config_path = (
            Path(__file__).resolve().parents[1]
            / "packaging"
            / "ubuntu"
            / "rootfs"
            / "etc"
            / "meshsecretary"
            / "config.ini"
        )

        config_text = config_path.read_text(encoding="utf-8")

        self.assertIn("*read [password] <N>", config_text)
        self.assertIn("*ls [password]", config_text)
        self.assertIn("*cat [password] <filename> [N]", config_text)
        self.assertIn("read_password_hash =", config_text)
        self.assertIn("password_session_seconds = 1200", config_text)

    def test_deb_builder_uses_requested_architecture_in_filename_and_metadata(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        build_deb = load_build_deb_module()

        with tempfile.TemporaryDirectory() as temp_dir_name:
            package_path = build_deb.build_package(
                repo_root,
                Path(temp_dir_name),
                "Test Maintainer <test@example.invalid>",
                "amd64",
            )

            self.assertEqual(package_path.name, "meshsecretary_0.1.0_amd64.deb")
            self.assertTrue(package_path.exists())

            members = read_ar_members(package_path)
            control_tar = tarfile.open(
                fileobj=io.BytesIO(members["control.tar.gz"]),
                mode="r:gz",
            )
            control_text = control_tar.extractfile("control").read().decode("utf-8")
            self.assertIn("Architecture: amd64", control_text)
            self.assertIn("Depends: python3 (>= 3.14), systemd", control_text)


if __name__ == "__main__":
    unittest.main()
