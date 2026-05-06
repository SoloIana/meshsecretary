from __future__ import annotations

import argparse
import logging
from pathlib import Path

from meshsecretary.app import MeshSecretaryApp
from meshsecretary.config import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Listen for Meshtastic messages, log them, and auto-reply.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.ini"),
        help="Path to the INI config file.",
    )
    return parser


def configure_logging(log_level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
    )


def main() -> None:
    args = build_parser().parse_args()
    settings = load_settings(args.config)
    configure_logging(settings.log_level)
    MeshSecretaryApp(settings).run()


if __name__ == "__main__":
    main()
