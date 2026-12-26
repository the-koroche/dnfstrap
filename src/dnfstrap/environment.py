"""Read-only checks for the host environment required by dnfstrap."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shlex
import shutil
import subprocess

from .commands import run_command


_SUPPORTED_IDS = {"fedora", "rhel", "centos", "rocky", "almalinux"}
_SUPPORTED_FAMILIES = {"fedora", "rhel", "centos"}


@dataclass(frozen=True)
class EnvironmentReport:
    """Result of the host OS and DNF checks."""

    os_id: str | None
    os_name: str | None
    dnf_path: str | None
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


def _read_os_release(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        try:
            parsed = shlex.split(raw_value, comments=False, posix=True)
        except ValueError:
            continue
        if parsed:
            values[key] = parsed[0]
    return values


def _is_supported_os(values: dict[str, str]) -> bool:
    os_id = values.get("ID", "").lower()
    if os_id in _SUPPORTED_IDS:
        return True
    id_like = {item.lower() for item in values.get("ID_LIKE", "").split()}
    return bool(id_like & _SUPPORTED_FAMILIES)


def check_environment(
    os_release_path: Path = Path("/etc/os-release"),
    *,
    which=shutil.which,
    run=run_command,
) -> EnvironmentReport:
    """Check for a Fedora/RHEL-family host and a working dnf executable.

    The check does not require root privileges and does not modify the host.
    """
    errors: list[str] = []
    os_id: str | None = None
    os_name: str | None = None

    os_release_read = True
    try:
        os_release = _read_os_release(os_release_path)
    except OSError as error:
        os_release_read = False
        errors.append(f"Unable to read {os_release_path}: {error}")
        os_release = {}

    os_id = os_release.get("ID")
    os_name = os_release.get("PRETTY_NAME") or os_release.get("NAME")

    if os_release_read and not _is_supported_os(os_release):
        detected = os_name or os_id or "unknown"
        errors.append(
            f"Unsupported operating system: {detected}. "
            "dnfstrap requires Fedora or a RHEL-compatible distribution."
        )

    dnf_path = which("dnf")
    if dnf_path is None:
        errors.append("The 'dnf' executable was not found in PATH.")
    else:
        try:
            result = run(
                [dnf_path, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(f"Unable to run 'dnf --version': {error}")
        else:
            if result.returncode != 0:
                detail = (result.stderr or result.stdout or "").strip()
                message = f"'dnf --version' exited with status {result.returncode}."
                if detail:
                    message = f"{message} {detail}"
                errors.append(message)

    return EnvironmentReport(
        os_id=os_id,
        os_name=os_name,
        dnf_path=dnf_path,
        errors=tuple(errors),
    )
