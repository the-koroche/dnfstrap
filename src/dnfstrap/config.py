"""Declarative configuration and encrypted credentials helpers."""
from pathlib import Path
from typing import Any
import base64
import os
import yaml


def build_config(*, hostname="fedora", timezone="UTC", locale="en_US.UTF-8",
                 installer_language="en", keyboard_layout="us", locale_encoding="UTF-8",
                 console_font="default", packages=None, audio="pipewire",
                 disk=None, partitioning=None, boot=None, user=None,
                 swap=None, network=None, time_sync=True, package_options=None) -> dict[str, Any]:
    """Build the versioned, declarative installer configuration.

    Installer UI language is deliberately separate from the installed system locale.
    """
    package_options = package_options or {}
    return {
        "version": 2,
        "system": {
            "hostname": hostname.strip(),
            "locale": locale.strip(),
            "timezone": timezone.strip(),
            "time_sync": bool(time_sync),
            "keyboard_layout": keyboard_layout,
            "locale_encoding": locale_encoding,
            "console_font": console_font,
        },
        "installer": {"language": installer_language},
        "storage": {
            "disk": disk or {"device": None, "identity": None},
            "partitioning": partitioning or {
                "mode": "guided", "table": "gpt", "layout": "efi-root",
                "filesystem": "btrfs", "compression": "zstd", "snapshots": "none",
                "swap": "none", "encryption": {"enabled": False, "type": "luks2",
                "password": {"source": "prompt"}},
                "lvm": {"enabled": False, "volume_group": "fedora"},
                "partitions": [], "mount_root": None,
            },
            "swap": swap or {"type": "none"},
        },
        "boot": boot or {"mode": "uefi", "loader": "grub", "secure_boot": "auto"},
        "users": user or {"root": {"enabled": False, "password": {"source": "disabled"}}, "accounts": []},
        "network": network or {"hostname": hostname.strip(), "dhcp": True, "wireless": {"enabled": False}},
        "packages": {
            "manager": "dnf",
            "groups": package_options,
            "additional": list(packages or []),
            "audio": audio,
        },
    }


def dump_config(config: dict[str, Any]) -> str:
    return yaml.safe_dump(config, sort_keys=False, allow_unicode=True, default_flow_style=False)


def write_config(config: dict[str, Any], destination: str | Path) -> Path:
    path = Path(destination)
    path.write_text(dump_config(config), encoding="utf-8")
    return path


def write_credentials(credentials: dict[str, str], destination: str | Path, passphrase: str) -> Path:
    """Write secrets to a separate authenticated encrypted file (never plaintext)."""
    if not passphrase:
        raise ValueError("A credentials-file encryption passphrase is required.")
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    salt = os.urandom(16)
    key = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(passphrase.encode("utf-8"))
    token = Fernet(base64.urlsafe_b64encode(key)).encrypt(
        yaml.safe_dump(credentials, sort_keys=True).encode("utf-8")
    )
    path = Path(destination)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(b"DNFSTRAP-CREDS-1" + salt + token)
    return path


def read_credentials(source: str | Path, passphrase: str) -> dict[str, str]:
    """Decrypt a credentials vault. Intended for the future installer backend."""
    from cryptography.fernet import Fernet, InvalidToken
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    payload = Path(source).read_bytes()
    header = b"DNFSTRAP-CREDS-1"
    if not payload.startswith(header) or len(payload) <= len(header) + 16:
        raise ValueError("Invalid or unsupported credentials file.")
    salt = payload[len(header):len(header) + 16]
    token = payload[len(header) + 16:]
    key = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1).derive(passphrase.encode("utf-8"))
    try:
        data = Fernet(base64.urlsafe_b64encode(key)).decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Incorrect credentials passphrase or damaged file.") from exc
    credentials = yaml.safe_load(data)
    if not isinstance(credentials, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in credentials.items()):
        raise ValueError("Credentials file has an invalid payload.")
    return credentials
