"""Configuration model and YAML serialization.

This module deliberately performs no system operations.
"""

from pathlib import Path
from typing import Any

import yaml


def build_config(
    *,
    profile: str,
    hostname: str,
    timezone: str,
    locale: str,
    packages: list[str],
    audio: str,
) -> dict[str, Any]:
    """Build the serializable configuration document."""
    return {
        "version": 1,
        "profile": profile,
        "system": {
            "hostname": hostname.strip(),
            "timezone": timezone.strip(),
            "locale": locale.strip(),
        },
        "packages": packages,
        "audio": {
            "provider": audio,
        },
    }


def dump_config(config: dict[str, Any]) -> str:
    """Serialize a configuration as readable YAML."""
    return yaml.safe_dump(
        config,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )


def write_config(config: dict[str, Any], destination: str | Path) -> Path:
    """Write YAML to the requested file; does not execute system commands."""
    path = Path(destination)
    path.write_text(dump_config(config), encoding="utf-8")
    return path
