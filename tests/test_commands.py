from __future__ import annotations

import logging
import subprocess

from dnfstrap.commands import run_command


def test_run_command_logs_the_command_at_debug_level(monkeypatch, caplog):
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout="{}", stderr="")

    monkeypatch.setattr("dnfstrap.commands.subprocess.run", fake_run)

    with caplog.at_level(logging.DEBUG, logger="dnfstrap.commands"):
        result = run_command(["lsblk", "--json", "--bytes"], capture_output=True, text=True)

    assert result.returncode == 0
    assert "Running command: lsblk --json --bytes" in caplog.text
