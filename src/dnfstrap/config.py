"""Declarative configuration model. Secrets are represented as prompts, never serialized."""
from pathlib import Path
from typing import Any
import yaml


def build_config(*, profile="tty-minimal", hostname="fedora", timezone="UTC",
                 locale="en_US.UTF-8", packages=None, audio="pipewire",
                 disk=None, partitioning=None, boot=None, user=None) -> dict[str, Any]:
    return {
        "version": 1,
        "profile": profile,
        "system": {"hostname": hostname.strip(), "timezone": timezone.strip(), "locale": locale.strip()},
        "storage": {
            "disk": disk or {"device": None, "identity": None},
            "partitioning": partitioning or {
                "mode": "guided", "table": "gpt", "layout": "efi-root",
                "filesystem": "btrfs", "swap": "none",
                "encryption": {"enabled": False, "type": "luks2", "password": {"source": "prompt"}},
                "lvm": {"enabled": False, "volume_group": "fedora"},
                "manual_partitions": [],
            },
        },
        "boot": boot or {"mode": "uefi", "loader": "grub", "secure_boot": "auto"},
        "users": user or {"root": {"enabled": False, "password": {"source": "prompt"}}, "accounts": []},
        "packages": packages or [],
        "audio": {"provider": audio},
    }


def dump_config(config: dict[str, Any]) -> str:
    return yaml.safe_dump(config, sort_keys=False, allow_unicode=True, default_flow_style=False)


def write_config(config: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.write_text(dump_config(config), encoding="utf-8")
    return path
