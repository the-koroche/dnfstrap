from dnfstrap.config import build_config, dump_config


def test_build_config_contains_selected_values():
    config = build_config(
        profile="tty-minimal",
        hostname="fedora",
        timezone="Europe/Nicosia",
        locale="en_US.UTF-8",
        packages=["vim", "git"],
        audio="pipewire",
    )

    assert config["profile"] == "tty-minimal"
    assert config["system"]["hostname"] == "fedora"
    assert config["system"]["timezone"] == "Europe/Nicosia"
    assert config["packages"] == ["vim", "git"]
    assert config["audio"]["provider"] == "pipewire"


def test_dump_config_returns_yaml():
    config = build_config(
        profile="tty-minimal",
        hostname="fedora",
        timezone="UTC",
        locale="en_US.UTF-8",
        packages=["vim"],
        audio="none",
    )

    yaml_text = dump_config(config)

    assert "profile: tty-minimal" in yaml_text
    assert "provider: 'none'" in yaml_text or "provider: none" in yaml_text
