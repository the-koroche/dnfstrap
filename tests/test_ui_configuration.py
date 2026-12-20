from dnfstrap.config import build_config
from dnfstrap.disk_screens import _normalize_flags
from dnfstrap.settings_screens import SECTIONS
from dnfstrap.tui_app import parse_manual_partitions


def test_all_main_settings_have_nested_sections():
    expected = {
        "language", "locales", "repositories", "swap", "boot", "kernels",
        "firmware", "hostname", "authentication", "profile", "applications",
        "network", "dnf", "packages", "timezone", "ntp",
    }
    assert expected.issubset(SECTIONS)
    for options in SECTIONS.values():
        ids = [option["id"] for option in options]
        assert len(ids) == len(set(ids))


def test_multiple_new_partitions_are_allowed():
    parts = parse_manual_partitions(
        "new /boot/efi 1GiB vfat esp,boot,format\n"
        "new / rest btrfs format,compress"
    )
    assert len(parts) == 2
    assert parts[0]["mountpoint"] == "/boot/efi"
    assert parts[1]["mountpoint"] == "/"


def test_partition_flags_are_normalized():
    assert _normalize_flags("esp,format") == ["esp", "format"]
    assert _normalize_flags(["boot", "format"]) == ["boot", "format"]
    assert _normalize_flags(None) == []


def test_build_config_persists_keyboard_and_locale():
    config = build_config(keyboard_layout="us", locale_encoding="UTF-8", console_font="default")
    assert config["system"]["keyboard_layout"] == "us"
    assert config["system"]["locale_encoding"] == "UTF-8"
    assert config["system"]["console_font"] == "default"
