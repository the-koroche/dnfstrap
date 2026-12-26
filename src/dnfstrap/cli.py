"""Command-line entry point for dnfstrap."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from .environment import check_environment
from .logging_utils import configure_logging
from .wizard import launch


logger = logging.getLogger("dnfstrap")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dnfstrap",
        description="A guided Fedora and RHEL-family system configuration tool.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="enable DEBUG logging, including external commands",
    )
    parser.add_argument(
        "--log-file",
        metavar="PATH",
        help="also write logs to PATH",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="dnfstrap 0.2.0",
    )

    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    commands.add_parser("check", help="check the host operating system and DNF")
    commands.add_parser("config", help="configuration CLI (not implemented yet)")
    commands.add_parser("install", help="installation command (not implemented yet)")
    return parser


def _check_host() -> int:
    report = check_environment()
    if report.os_name:
        logger.info("Current system is %s", report.os_name)

    if not report.ok:
        logger.error("Host environment check failed.")
        for error in report.errors:
            logger.error("%s", error)
        return 1

    logger.info("DNF is available and working: %s", report.dnf_path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    configure_logging(debug=args.debug, log_file=args.log_file)

    if args.command == "check":
        return _check_host()

    if args.command in {"config", "install"}:
        logger.warning("The '%s' command is not implemented yet.", args.command)
        return 2

    report = check_environment()
    if report.os_name:
        logger.info("Current system is %s", report.os_name)
    if not report.ok:
        logger.error("dnfstrap cannot start because the host environment is not supported.")
        for error in report.errors:
            logger.error("%s", error)
        return 1

    logger.info("DNF is available and working: %s", report.dnf_path)
    launch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
