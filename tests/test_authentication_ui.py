from dnfstrap.authentication_screens import password_strength, validate_username
from dnfstrap.config import read_credentials, write_credentials


def test_username_validation_matches_linux_account_conventions():
    assert validate_username("theko") is None
    assert validate_username("_service") is None
    assert validate_username("build-user") is None
    assert validate_username("BadName") is not None
    assert validate_username("1user") is not None
    assert validate_username("x" * 33) is not None


def test_password_strength_indicator():
    assert password_strength("") == "Not set"
    assert password_strength("short") == "Weak"
    assert password_strength("longpassword1") == "Moderate"
    assert password_strength("A-longer-password-42") == "Strong"


def test_credentials_are_stored_only_in_encrypted_vault(tmp_path):
    credentials = {
        "root_password": "root-secret-value",
        "user:theko": "user-secret-value",
    }
    destination = tmp_path / "dnfstrap.credentials"
    write_credentials(credentials, destination, "vault-passphrase-2026")
    payload = destination.read_bytes()
    assert b"root-secret-value" not in payload
    assert b"user-secret-value" not in payload
    assert read_credentials(destination, "vault-passphrase-2026") == credentials
