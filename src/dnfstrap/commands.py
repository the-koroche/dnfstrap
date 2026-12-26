"""External command execution with consistent debug logging."""

from __future__ import annotations

import logging
import shlex
import subprocess
from collections.abc import Sequence
from typing import Any


logger = logging.getLogger("dnfstrap.commands")


def run_command(command: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run a command and log its exact argument vector at DEBUG level."""
    args = [str(part) for part in command]
    logger.debug("Running command: %s", shlex.join(args))
    return subprocess.run(args, **kwargs)
