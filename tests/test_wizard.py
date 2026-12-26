from __future__ import annotations

import yaml

from dnfstrap.wizard import PAGES, build_export, default_state, load_messages


def test_default_state_covers_every_wizard_field():
    values = default_state()
    expected = {
        field["id"]
        for page in PAGES
        for field in page["fields"]
    }

    assert set(values) == expected
    assert values["installer_language"] == "en_US"
    assert values["system_locale"] == "en_US.UTF-8"


def test_export_keeps_installer_language_separate_from_system_locale():
    values = default_state()
    values["installer_language"] = "en_US"
    values["system_locale"] = "ru_RU.UTF-8"

    config = build_export(values)

    assert config["installer"]["language"] == "en_US"
    assert config["system"]["locale"] == "ru_RU.UTF-8"


def test_export_is_yaml_serializable_and_configuration_only():
    values = default_state()
    config = build_export(values)
    rendered = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
    restored = yaml.safe_load(rendered)

    assert restored == config
    assert config["schema_version"] == 1
    assert config["installation"] == {
        "implemented": False,
        "mode": "configuration-only",
    }


def test_export_contains_no_password_material():
    values = default_state()
    config = build_export(values)
    rendered = yaml.safe_dump(config, sort_keys=False, allow_unicode=True).lower()

    assert "password:" not in rendered
    assert "password_hash" not in rendered
    assert "credentials" not in rendered


def test_interface_messages_have_english_fallback():
    messages = load_messages("en_US")

    assert messages
    assert "welcome.title" in messages


def test_field_visibility_supports_single_and_multiple_conditions():
    from dnfstrap.wizard import field_is_visible

    assert field_is_visible(
        {"visible_if": {"install_target": "disk", "filesystem": "btrfs"}},
        {"install_target": "disk", "filesystem": "btrfs"},
    )
    assert not field_is_visible(
        {"visible_if": {"install_target": "disk", "filesystem": "btrfs"}},
        {"install_target": "directory", "filesystem": "btrfs"},
    )
    assert field_is_visible(
        {"visible_if": {"network_mode": ["copy_current", "default"]}},
        {"network_mode": "default"},
    )
    assert not field_is_visible(
        {"visible_if": {"network_mode": ["copy_current", "default"]}},
        {"network_mode": "offline"},
    )


def test_disk_fields_follow_selected_storage_options():
    from dnfstrap.wizard import field_is_visible

    assert field_is_visible(
        {"visible_if": {"install_target": "disk", "partitioning": "manual"}},
        {"install_target": "disk", "partitioning": "manual"},
    )
    assert not field_is_visible(
        {"visible_if": {"install_target": "disk", "partitioning": "manual"}},
        {"install_target": "disk", "partitioning": "guided"},
    )
    assert field_is_visible(
        {"visible_if": {"install_target": "disk", "use_luks": True}},
        {"install_target": "disk", "use_luks": True},
    )
    assert not field_is_visible(
        {"visible_if": {"install_target": "disk", "use_swap": True, "swap_type": ["partition", "file"]}},
        {"install_target": "disk", "use_swap": True, "swap_type": "zram"},
    )


def test_export_omits_inactive_disk_options():
    values = default_state()
    values["install_target"] = "directory"
    values["bootstrap_directory"] = "/target"
    config = build_export(values)["storage"]

    assert config["disk"] is None
    assert config["bootstrap_directory"] == "/target"
    assert config["partitioning"] is None
    assert config["manual_layout"] == []
    assert config["encryption"]["enabled"] is False
    assert config["lvm"]["enabled"] is False
    assert config["swap"]["enabled"] is False



def test_storage_layout_export_preserves_size_expression_not_resolved_bytes():
    values = default_state()
    values["install_target"] = "disk"
    values["storage_layout"] = [
        {
            "kind": "volume",
            "device": "/dev/sda3",
            "parent": "/dev/sda",
            "size_input": "remaining-60GiB",
            "size_bytes": 100 * 1024**3,
            "size": "100.0 GiB",
        }
    ]

    layout = build_export(values)["storage"]["layout"]

    assert layout == [
        {
            "kind": "volume",
            "device": "/dev/sda3",
            "parent": "/dev/sda",
            "size_input": "remaining-60GiB",
        }
    ]
    assert "size_bytes" not in str(layout)
