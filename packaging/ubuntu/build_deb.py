from __future__ import annotations

import argparse
import hashlib
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
from typing import Dict, List, Optional, Sequence, Tuple

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.11+ uses tomllib
    import tomli as tomllib


PACKAGE_NAME = "meshsecretary"
VENDORED_PACKAGES = [
    "certifi",
    "google",
    "idna",
    "meshtastic",
    "packaging",
    "pubsub",
    "requests",
    "serial",
    "tabulate",
    "urllib3",
    "yaml",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a Debian package for MeshSecretary without dpkg tooling.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("dist"),
        help="Directory where the .deb package will be written.",
    )
    parser.add_argument(
        "--maintainer",
        default="MeshSecretary Maintainers <packages@example.invalid>",
        help="Maintainer value written into the Debian control file.",
    )
    parser.add_argument(
        "--architecture",
        default="amd64",
        help="Debian package architecture to write into control metadata.",
    )
    parser.add_argument(
        "--python",
        dest="python_version",
        type=normalize_python_version,
        help=(
            "Target Python minor version for vendored site-packages and Debian "
            "dependency metadata, for example 3.12."
        ),
    )
    parser.add_argument(
        "--_python-resolved",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args()


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_version(root: Path) -> str:
    data = load_pyproject(root)
    return data["project"]["version"]


def load_default_python_version(root: Path) -> str:
    requires_python = load_pyproject(root)["project"]["requires-python"]
    match = re.fullmatch(r">=\s*(\d+\.\d+)", requires_python)
    if match is None:
        raise ValueError(f"Unsupported requires-python format: {requires_python}")
    return match.group(1)


def load_python_dependency(python_version: str) -> str:
    return f"python3 (>= {python_version})"


def load_pyproject(root: Path) -> Dict[str, object]:
    pyproject = root / "pyproject.toml"
    with pyproject.open("rb") as handle:
        return tomllib.load(handle)


def find_site_packages(python_version: str) -> Path:
    site_packages = Path(sysconfig.get_paths()["purelib"])
    if not site_packages.is_dir():
        raise FileNotFoundError(
            f"Could not locate the active site-packages directory for Python {python_version}: "
            f"{site_packages}"
        )
    return site_packages


def normalize_python_version(value: str) -> str:
    normalized = value.strip()
    if re.fullmatch(r"\d+\.\d+", normalized) is None:
        raise argparse.ArgumentTypeError(
            f"Expected a Python minor version like 3.12, got: {value!r}"
        )
    return normalized


def clean_copy(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(
            source,
            destination,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def ensure_executable(path: Path) -> None:
    current_mode = path.stat().st_mode
    path.chmod(current_mode | 0o111)


def stage_rootfs(root: Path, data_root: Path) -> None:
    rootfs = root / "packaging" / "ubuntu" / "rootfs"
    for source in rootfs.rglob("*"):
        if source.is_dir():
            continue
        relative = source.relative_to(rootfs)
        destination = data_root / relative
        clean_copy(source, destination)

    ensure_executable(data_root / "usr" / "bin" / PACKAGE_NAME)


def stage_application(root: Path, data_root: Path) -> None:
    app_root = data_root / "usr" / "lib" / PACKAGE_NAME / "app"
    clean_copy(root / "meshsecretary", app_root / "meshsecretary")

    doc_root = data_root / "usr" / "share" / "doc" / PACKAGE_NAME
    doc_root.mkdir(parents=True, exist_ok=True)
    clean_copy(root / "README.md", doc_root / "README.md")


def stage_vendored_packages(root: Path, data_root: Path, python_version: str) -> None:
    site_packages = find_site_packages(python_version)
    vendor_root = data_root / "usr" / "lib" / PACKAGE_NAME / "vendor"
    vendor_root.mkdir(parents=True, exist_ok=True)

    for package_name in VENDORED_PACKAGES:
        source = site_packages / package_name
        if not source.exists():
            raise FileNotFoundError(f"Missing vendored dependency: {source}")
        clean_copy(source, vendor_root / package_name)


def iter_files(root: Path) -> List[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def write_md5sums(data_root: Path, control_root: Path) -> None:
    lines = []
    for file_path in iter_files(data_root):
        digest = hashlib.md5(file_path.read_bytes()).hexdigest()
        relative = file_path.relative_to(data_root).as_posix()
        lines.append(f"{digest}  {relative}")
    (control_root / "md5sums").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_control_files(
    root: Path,
    data_root: Path,
    control_root: Path,
    version: str,
    maintainer: str,
    architecture: str,
    python_version: str,
) -> None:
    total_bytes = sum(path.stat().st_size for path in iter_files(data_root))
    installed_size = max(1, math.ceil(total_bytes / 1024))
    python_dependency = load_python_dependency(python_version)
    control_text = "\n".join(
        [
            f"Package: {PACKAGE_NAME}",
            f"Version: {version}",
            "Section: net",
            "Priority: optional",
            f"Architecture: {architecture}",
            f"Maintainer: {maintainer}",
            f"Depends: {python_dependency}, systemd",
            f"Installed-Size: {installed_size}",
            "Description: Meshtastic auto-reply service with systemd integration",
            " MeshSecretary listens for Meshtastic text packets over TCP or USB serial, logs them,",
            " and automatically replies to the sender.",
            "",
        ]
    )
    (control_root / "control").write_text(control_text, encoding="utf-8")
    (control_root / "conffiles").write_text(
        "/etc/meshsecretary/config.ini\n",
        encoding="utf-8",
    )

    scripts_root = root / "packaging" / "ubuntu" / "control"
    for script_name in ("postinst", "postrm"):
        destination = control_root / script_name
        clean_copy(scripts_root / script_name, destination)
        ensure_executable(destination)

    write_md5sums(data_root, control_root)


def build_tarball(source_dir: Path, destination: Path) -> None:
    with tarfile.open(destination, "w:gz", format=tarfile.GNU_FORMAT) as archive:
        for path in sorted(source_dir.rglob("*")):
            archive.add(path, arcname=path.relative_to(source_dir))


def ar_header(name: str, size: int, mode: int = 0o100644) -> bytes:
    encoded_name = f"{name}/".encode("ascii")
    if len(encoded_name) > 16:
        raise ValueError(f"ar member name too long: {name}")
    fields = [
        encoded_name.ljust(16, b" "),
        b"0".ljust(12, b" "),
        b"0".ljust(6, b" "),
        b"0".ljust(6, b" "),
        oct(mode)[2:].encode("ascii").ljust(8, b" "),
        str(size).encode("ascii").ljust(10, b" "),
        b"`\n",
    ]
    return b"".join(fields)


def write_ar_archive(destination: Path, members: List[Tuple[str, bytes]]) -> None:
    with destination.open("wb") as handle:
        handle.write(b"!<arch>\n")
        for name, payload in members:
            handle.write(ar_header(name, len(payload)))
            handle.write(payload)
            if len(payload) % 2 == 1:
                handle.write(b"\n")


def build_package(
    root: Path,
    output_dir: Path,
    maintainer: str,
    architecture: str,
    python_version: Optional[str] = None,
) -> Path:
    version = load_version(root)
    resolved_python_version = python_version or load_default_python_version(root)
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        data_root = temp_dir / "data"
        control_root = temp_dir / "control"
        data_root.mkdir()
        control_root.mkdir()

        stage_rootfs(root, data_root)
        stage_application(root, data_root)
        stage_vendored_packages(root, data_root, resolved_python_version)
        write_control_files(
            root,
            data_root,
            control_root,
            version,
            maintainer,
            architecture,
            resolved_python_version,
        )

        data_tar = temp_dir / "data.tar.gz"
        control_tar = temp_dir / "control.tar.gz"
        build_tarball(data_root, data_tar)
        build_tarball(control_root, control_tar)

        package_path = output_dir / f"{PACKAGE_NAME}_{version}_{architecture}.deb"
        members = [
            ("debian-binary", b"2.0\n"),
            ("control.tar.gz", control_tar.read_bytes()),
            ("data.tar.gz", data_tar.read_bytes()),
        ]
        write_ar_archive(package_path, members)
        return package_path


def main() -> None:
    args = parse_args()
    root = repo_root()
    target_python_version = args.python_version or load_default_python_version(root)
    if should_reexec_with_uv(target_python_version, args._python_resolved):
        rerun_with_uv(root, target_python_version, sys.argv[1:])

    package_path = build_package(
        root,
        args.output_dir,
        args.maintainer,
        args.architecture,
        target_python_version,
    )
    print(package_path)


def current_python_version() -> str:
    version_info = sys.version_info
    major = getattr(version_info, "major", version_info[0])
    minor = getattr(version_info, "minor", version_info[1])
    return f"{major}.{minor}"


def should_reexec_with_uv(target_python_version: str, already_resolved: bool) -> bool:
    return not already_resolved and current_python_version() != target_python_version


def rerun_with_uv(root: Path, target_python_version: str, original_args: Sequence[str]) -> None:
    forwarded_args = [arg for arg in original_args if not arg.startswith("--python")]
    command = [
        "uv",
        "run",
        "--python",
        target_python_version,
        "python",
        str(Path(__file__).resolve()),
        *forwarded_args,
        "--python",
        target_python_version,
        "--_python-resolved",
    ]
    subprocess.run(command, cwd=root, check=True)
    raise SystemExit(0)


if __name__ == "__main__":
    main()
