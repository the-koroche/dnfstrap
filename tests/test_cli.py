from __future__ import annotations

import logging

import pytest

from dnfstrap import cli
from dnfstrap.logging_utils import configure_logging


class GoodReport:
    os_name = "Fedora Linux 45"
    dnf_path = "/usr/bin/dnf"
    errors: tuple[str, ...] = ()
    ok = True


def test_help_is_available_without_running_host_checks(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_environment", lambda: pytest.fail("host check should not run"))

    with pytest.raises(SystemExit) as result:
        cli.main(["--help"])

    assert result.value.code == 0
    output = capsys.readouterr().out
    assert "usage: dnfstrap" in output
    assert "check" in output


def test_check_command_reports_current_system(monkeypatch, capsys):
    monkeypatch.setattr(cli, "check_environment", lambda: GoodReport())

    assert cli.main(["check"]) == 0

    output = capsys.readouterr().out
    assert "INFO: Current system is Fedora Linux 45" in output
    assert "INFO: DNF is available and working: /usr/bin/dnf" in output


def test_placeholder_command_returns_not_implemented(monkeypatch, capsys):
    assert cli.main(["config"]) == 2
    assert "WARNING: The 'config' command is not implemented yet." in capsys.readouterr().err


def test_logging_splits_stdout_and_stderr_and_writes_file(tmp_path, capsys):
    log_path = tmp_path / "logs" / "dnfstrap.log"
    configure_logging(debug=True, log_file=str(log_path))
    logger = logging.getLogger("dnfstrap.test")

    logger.debug("command: lsblk --json")
    logger.info("ready")
    logger.warning("warning")
    logger.error("error")

    captured = capsys.readouterr()
    assert "DEBUG: command: lsblk --json" in captured.out
    assert "INFO: ready" in captured.out
    assert "WARNING: warning" in captured.err
    assert "ERROR: error" in captured.err

    saved = log_path.read_text(encoding="utf-8")
    assert "DEBUG dnfstrap.test: command: lsblk --json" in saved
    assert "ERROR dnfstrap.test: error" in saved
