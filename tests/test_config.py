from pathlib import Path
import pytest
from dnfstrap.config import build_config, dump_config, read_credentials, write_credentials


def test_storage_and_user_configuration():
    config = build_config(
        disk={"device": "/dev/vda", "identity": "serial-123"},
        partitioning={"mode": "guided", "filesystem": "btrfs",
                      "encryption": {"enabled": True, "type": "luks2", "password": {"source": "credentials", "key": "encryption_password"}},
                      "lvm": {"enabled": True, "volume_group": "fedora"}},
        user={"root": {"enabled": False, "password": {"source": "disabled"}},
              "accounts": [{"username": "tester", "groups": ["wheel"], "password": {"source": "prompt"}}]},
    )
    assert config["storage"]["disk"]["device"] == "/dev/vda"
    assert config["storage"]["partitioning"]["encryption"]["enabled"]
    assert config["storage"]["partitioning"]["lvm"]["enabled"]
    assert config["users"]["accounts"][0]["username"] == "tester"


def test_secrets_are_references_not_plaintext():
    yaml_text = dump_config(build_config(user={
        "root": {"enabled": True, "password": {"source": "prompt"}},
        "accounts": [{"username": "tester", "password": {"source": "credentials", "key": "user_password"}}],
    }))
    assert "source: credentials" in yaml_text
    assert "hunter2" not in yaml_text


def test_credentials_round_trip_and_private_permissions(tmp_path: Path):
    pytest.importorskip("cryptography")
    destination = tmp_path / "credentials.enc"
    secrets = {"user_password": "not-in-cleartext", "encryption_password": "disk secret"}
    write_credentials(secrets, destination, "vault passphrase")
    payload = destination.read_bytes()
    assert b"not-in-cleartext" not in payload
    assert destination.stat().st_mode & 0o777 == 0o600
    assert read_credentials(destination, "vault passphrase") == secrets


def test_credentials_reject_wrong_passphrase(tmp_path: Path):
    pytest.importorskip("cryptography")
    destination = tmp_path / "credentials.enc"
    write_credentials({"user_password": "secret"}, destination, "correct")
    with pytest.raises(ValueError, match="Incorrect credentials"):
        read_credentials(destination, "incorrect")


def test_credentials_require_passphrase(tmp_path: Path):
    pytest.importorskip("cryptography")
    with pytest.raises(ValueError):
        write_credentials({"user_password": "secret"}, tmp_path / "credentials.enc", "")


def test_v2_installer_language_is_separate_from_system_locale():
    config = build_config(installer_language="ru", locale="ru_RU.UTF-8", time_sync=False)
    assert config["version"] == 2
    assert config["installer"]["language"] == "ru"
    assert config["system"]["locale"] == "ru_RU.UTF-8"
    assert config["system"]["time_sync"] is False
    assert config["packages"]["manager"] == "dnf"


def test_multicount_account_configuration():
    accounts = [
        {"username": "alice", "groups": ["wheel"], "password": {"source": "prompt"}},
        {"username": "bob", "groups": ["audio"], "password": {"source": "credentials", "key": "account:bob"}},
    ]
    config = build_config(user={
        "root": {"enabled": False, "password": {"source": "disabled"}},
        "accounts": accounts,
    })
    assert [a["username"] for a in config["users"]["accounts"]] == ["alice", "bob"]
