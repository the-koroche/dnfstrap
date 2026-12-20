from dnfstrap.config import build_config, dump_config


def test_storage_and_user_configuration():
    config = build_config(
        disk={"device": "/dev/vda", "identity": "serial-123"},
        partitioning={"mode": "guided", "filesystem": "btrfs",
                      "encryption": {"enabled": True, "type": "luks2", "password": {"source": "prompt"}},
                      "lvm": {"enabled": True, "volume_group": "fedora"}},
        user={"root": {"enabled": False, "password": {"source": "prompt"}},
              "accounts": [{"username": "tester", "groups": ["wheel"], "password": {"source": "prompt"}}]},
    )
    assert config["storage"]["disk"]["device"] == "/dev/vda"
    assert config["storage"]["partitioning"]["encryption"]["enabled"]
    assert config["storage"]["partitioning"]["lvm"]["enabled"]
    assert config["users"]["accounts"][0]["username"] == "tester"


def test_secrets_are_prompt_references_not_plaintext():
    yaml_text = dump_config(build_config(user={
        "root": {"enabled": True, "password": {"source": "prompt"}},
        "accounts": [{"username": "tester", "password": {"source": "prompt"}}],
    }))
    assert "source: prompt" in yaml_text
    assert "hunter2" not in yaml_text
