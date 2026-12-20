"""Archinstall-style nested configuration menus for Fedora settings.

This module contains only UI state. It does not execute system commands.
"""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, Select, Static, TextArea


# Each option is independent and can be previewed, edited, reset, and saved.
# legacy_index keeps the existing versioned config builder compatible.
SECTIONS: dict[str, list[dict[str, Any]]] = {
    "language": [
        {"id": "language", "label": "Installer language", "kind": "select", "choices": [("English", "en"), ("Русский", "ru")], "default": "en", "legacy_index": 0},
    ],
    "locales": [
        {"id": "keymap", "label": "Keyboard layout", "kind": "input", "default": "us", "legacy_index": 1},
        {"id": "locale", "label": "Locale language", "kind": "select", "choices": [("English (US)", "en_US.UTF-8"), ("English (UK)", "en_GB.UTF-8"), ("Russian", "ru_RU.UTF-8"), ("German", "de_DE.UTF-8"), ("French", "fr_FR.UTF-8"), ("Cyprus Greek", "el_CY.UTF-8")], "default": "en_US.UTF-8", "legacy_index": 0},
        {"id": "encoding", "label": "Locale encoding", "kind": "select", "choices": [("UTF-8", "UTF-8"), ("ISO-8859-1", "ISO-8859-1")], "default": "UTF-8"},
        {"id": "console_font", "label": "Console font", "kind": "input", "default": "default"},
    ],
    "repositories": [
        {"id": "third_party", "label": "Third-party repositories", "kind": "multi", "choices": [("RPM Fusion Free", "rpmfusion-free"), ("RPM Fusion Nonfree", "rpmfusion-nonfree"), ("Fedora Cisco OpenH264", "fedora-cisco-openh264")], "default": []},
        {"id": "testing", "label": "Enable testing repositories", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "custom_mirrors", "label": "Custom mirror URLs (one per line)", "kind": "textarea", "default": ""},
        {"id": "custom_repositories", "label": "Custom repository definitions (one URL per line)", "kind": "textarea", "default": ""},
        {"id": "gpg_check", "label": "Require repository GPG checks", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true"},
    ],
    "swap": [
        {"id": "type", "label": "Swap configuration", "kind": "select", "choices": [("zram", "zram"), ("Swap partition", "partition"), ("Swap file", "file"), ("Disabled", "none")], "default": "zram", "legacy_index": 0},
        {"id": "size", "label": "Swap size", "kind": "input", "default": "8GiB", "legacy_index": 1},
        {"id": "algorithm", "label": "Compression algorithm", "kind": "select", "choices": [("zstd", "zstd"), ("lz4", "lz4"), ("lzo-rle", "lzo-rle")], "default": "zstd", "legacy_index": 2},
        {"id": "priority", "label": "Swap priority", "kind": "input", "default": "100"},
    ],
    "boot": [
        {"id": "mode", "label": "Firmware mode", "kind": "select", "choices": [("UEFI", "uefi"), ("BIOS / legacy", "bios")], "default": "uefi", "legacy_index": 0},
        {"id": "loader", "label": "Bootloader", "kind": "select", "choices": [("GRUB2", "grub"), ("systemd-boot", "systemd-boot"), ("No bootloader", "none")], "default": "grub", "legacy_index": 1},
        {"id": "uki", "label": "Unified kernel images", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "removable", "label": "Install to removable-media path", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "plymouth", "label": "Plymouth boot splash", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "secure_boot", "label": "Secure Boot policy", "kind": "select", "choices": [("Automatic", "auto"), ("Enabled", "enabled"), ("Disabled", "disabled")], "default": "auto", "legacy_index": 2},
    ],
    "kernels": [
        {"id": "kernels", "label": "Kernel packages", "kind": "multi", "choices": [("Fedora kernel (kernel)", "kernel"), ("Kernel core", "kernel-core"), ("Kernel modules", "kernel-modules"), ("Kernel modules extra", "kernel-modules-extra"), ("Kernel headers", "kernel-devel")], "default": ["kernel", "kernel-core", "kernel-modules"], "legacy_index": 0},
    ],
    "firmware": [
        {"id": "firmware", "label": "Optional firmware packages", "kind": "multi", "choices": [("AMD GPU firmware", "amd-gpu-firmware"), ("Intel GPU firmware", "intel-gpu-firmware"), ("Atheros firmware", "atheros-firmware"), ("Realtek firmware", "realtek-firmware"), ("Broadcom firmware", "broadcom-firmware")], "default": [], "legacy_index": 0},
        {"id": "extra_firmware", "label": "Additional firmware package names (one per line)", "kind": "textarea", "default": ""},
    ],
    "hostname": [
        {"id": "hostname", "label": "Hostname", "kind": "input", "default": "fedora", "legacy_index": 0},
    ],
    "authentication": [
        {"id": "root_enabled", "label": "Root account", "kind": "select", "choices": [("Locked (recommended)", "locked"), ("Enable root account", "enabled")], "default": "locked", "legacy_index": 1},
        {"id": "root_password", "label": "Root password handling", "kind": "select", "choices": [("Ask during installation", "prompt"), ("Do not set a root password", "disabled")], "default": "disabled"},
        {"id": "users", "label": "User accounts (username | full name | groups; one per line)", "kind": "textarea", "default": "", "legacy_index": 0},
        {"id": "sudo", "label": "Configure wheel group for sudo", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true"},
        {"id": "ssh_keys", "label": "Authorized SSH public keys (one per line)", "kind": "textarea", "default": ""},
    ],
    "profile": [
        {"id": "profile", "label": "System profile", "kind": "select", "choices": [("Minimal / TTY", "minimal"), ("Workstation", "workstation"), ("Server", "server"), ("Custom", "custom")], "default": "minimal", "legacy_index": 0},
        {"id": "desktop", "label": "Desktop environment", "kind": "select", "choices": [("None", "none"), ("GNOME", "gnome"), ("KDE Plasma", "kde"), ("XFCE", "xfce"), ("LXQt", "lxqt"), ("Cinnamon", "cinnamon"), ("MATE", "mate")], "default": "none", "legacy_index": 1},
        {"id": "graphics", "label": "Graphics driver policy", "kind": "select", "choices": [("Open source", "opensource"), ("NVIDIA proprietary (RPM Fusion)", "nvidia"), ("Automatic", "auto")], "default": "auto"},
        {"id": "greeter", "label": "Display manager / greeter", "kind": "select", "choices": [("GDM", "gdm"), ("SDDM", "sddm"), ("LightDM", "lightdm"), ("None", "none")], "default": "gdm"},
    ],
    "applications": [
        {"id": "bluetooth", "label": "Bluetooth", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false", "legacy_index": 2},
        {"id": "audio", "label": "Audio", "kind": "select", "choices": [("PipeWire", "pipewire"), ("PulseAudio", "pulseaudio"), ("None", "none")], "default": "pipewire", "legacy_index": 0},
        {"id": "printing", "label": "Print service (CUPS)", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false", "legacy_index": 1},
        {"id": "power", "label": "Power management", "kind": "select", "choices": [("Default", "default"), ("Tuned", "tuned"), ("Power-profiles-daemon", "power-profiles-daemon"), ("TLP", "tlp")], "default": "default", "legacy_index": 4},
        {"id": "firewall", "label": "Firewall", "kind": "select", "choices": [("firewalld", "firewalld"), ("Disabled", "none")], "default": "firewalld", "legacy_index": 3},
        {"id": "ssh_server", "label": "OpenSSH server", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "virtualization", "label": "Virtualization host packages", "kind": "select", "choices": [("Disabled", "false"), ("Enabled", "true")], "default": "false"},
        {"id": "fonts", "label": "Additional font packages (one per line)", "kind": "textarea", "default": ""},
    ],
    "network": [
        {"id": "mode", "label": "Network configuration", "kind": "select", "choices": [("NetworkManager + DHCP", "dhcp"), ("Manual configuration", "manual"), ("Leave network untouched", "none")], "default": "dhcp", "legacy_index": 0},
        {"id": "backend", "label": "Network backend", "kind": "select", "choices": [("NetworkManager", "NetworkManager"), ("systemd-networkd", "systemd-networkd")], "default": "NetworkManager"},
        {"id": "interface", "label": "Interface name", "kind": "input", "default": "", "legacy_index": 1},
        {"id": "address", "label": "IPv4 address / prefix", "kind": "input", "default": "", "legacy_index": 2},
        {"id": "gateway", "label": "Gateway", "kind": "input", "default": "", "legacy_index": 3},
        {"id": "dns", "label": "DNS servers (comma-separated)", "kind": "input", "default": "", "legacy_index": 4},
        {"id": "wifi_ssid", "label": "Wi-Fi SSID (optional)", "kind": "input", "default": ""},
    ],
    "dnf": [
        {"id": "parallel_downloads", "label": "Parallel downloads", "kind": "input", "default": "8", "legacy_index": 0},
        {"id": "fastest_mirror", "label": "Fastest mirror", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true", "legacy_index": 1},
        {"id": "keep_cache", "label": "Keep downloaded packages", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "false", "legacy_index": 2},
        {"id": "weak_deps", "label": "Install weak dependencies", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true", "legacy_index": 3},
        {"id": "color", "label": "Colored output", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true"},
        {"id": "metadata_timer", "label": "Metadata expiration (seconds)", "kind": "input", "default": "86400"},
        {"id": "clean_requirements", "label": "Clean unneeded dependencies", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true"},
    ],
    "packages": [
        {"id": "packages", "label": "Additional RPM packages (one per line)", "kind": "textarea", "default": "vim\ngit\ncurl", "legacy_index": 0},
    ],
    "timezone": [
        {"id": "timezone", "label": "Timezone (Region/City)", "kind": "input", "default": "UTC", "legacy_index": 0},
    ],
    "ntp": [
        {"id": "ntp", "label": "Automatic time synchronization (NTP)", "kind": "select", "choices": [("Enabled", "true"), ("Disabled", "false")], "default": "true", "legacy_index": 0},
    ],
}


def _display_value(option: dict[str, Any], value: Any) -> str:
    if option["kind"] == "multi":
        return ", ".join(value) if value else "None"
    if option["kind"] == "textarea":
        count = len([line for line in str(value).splitlines() if line.strip()])
        return f"{count} entries" if count else "Not set"
    if option["kind"] == "select":
        return next((label for label, item in option["choices"] if item == value), str(value))
    return str(value) if value not in (None, "") else "Not set"


class SettingValueScreen(ModalScreen[Any]):
    BINDINGS = [("escape", "cancel", "Back"), ("space", "toggle_current", "Toggle")]
    CSS = """
    SettingValueScreen { align: center middle; }
    #value-frame { width: 78%; height: 82%; border: round $primary; background: $surface; padding: 1 2; }
    #value-list { height: 1fr; }
    .hint { color: $text-muted; }
    """

    def __init__(self, option: dict[str, Any], value: Any):
        super().__init__()
        self.option = option
        self.value = list(value or []) if option["kind"] == "multi" else value
        self.selected = set(self.value) if option["kind"] == "multi" else set()

    def compose(self) -> ComposeResult:
        with Vertical(id="value-frame"):
            yield Static(self.option["label"])
            if self.option["kind"] in ("select", "multi"):
                if self.option["kind"] == "multi":
                    yield Static("Enter toggles an item. Select Done when finished.", classes="hint")
                    choices = self.option["choices"]
                    yield ListView(*(ListItem(Label(self._choice_label(v, label))) for label, v in choices), id="value-list")
                else:
                    choices = self.option["choices"]
                    yield ListView(*(ListItem(Label(label)) for label, _ in choices), id="value-list")
            elif self.option["kind"] == "textarea":
                yield TextArea(str(self.value or ""), id="value-text")
            else:
                yield Input(value=str(self.value or ""), password=self.option.get("secret", False), id="value-text")
            with Horizontal():
                yield Button("Done", id="done", variant="primary")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def action_toggle_current(self) -> None:
        if self.option["kind"] == "multi":
            listing = self.query_one("#value-list", ListView)
            if listing.index is not None:
                self.toggle_index(listing.index)

    def toggle_index(self, index: int) -> None:
        choices = self.option["choices"]
        if index < 0 or index >= len(choices):
            return
        label, value = choices[index]
        if value in self.selected:
            self.selected.remove(value)
        else:
            self.selected.add(value)
        self.query_one("#value-list", ListView).children[index].query_one(Label).update(
            self._choice_label(value, label)
        )

    def _choice_label(self, value: str, label: str) -> str:
        return f"[{'x' if value in self.selected else ' '}] {label}"

    def on_mount(self) -> None:
        if self.option["kind"] == "select":
            choices = self.option["choices"]
            current = next((i for i, (_, value) in enumerate(choices) if value == self.value), 0)
            self.query_one("#value-list", ListView).index = current

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "value-list":
            return
        index = event.list_view.index
        if index is None:
            return
        choices = self.option["choices"]
        label, value = choices[index]
        if self.option["kind"] == "multi":
            self.toggle_index(index)
        else:
            self.dismiss(value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "done":
            if self.option["kind"] == "multi":
                self.dismiss([value for _, value in self.option["choices"] if value in self.selected])
            elif self.option["kind"] == "textarea":
                self.dismiss(self.query_one("#value-text", TextArea).text)
            elif self.option["kind"] == "input":
                self.dismiss(self.query_one("#value-text", Input).value.strip())
            else:
                self.dismiss(self.value)


class SettingsMenuScreen(ModalScreen[dict[str, Any] | None]):
    """Nested per-section menu with per-option editing and a live value preview."""
    BINDINGS = [("escape", "cancel", "Back")]
    CSS = """
    SettingsMenuScreen { align: center middle; }
    #settings-frame { width: 92%; height: 90%; border: round $primary; background: $surface; padding: 1 2; }
    #settings-layout { height: 1fr; }
    #settings-list { width: 52%; border: round $primary; }
    #settings-preview { width: 1fr; border: round $primary; padding: 1 2; }
    #settings-actions { height: auto; }
    """

    def __init__(self, key: str, title: str, description: str, values: dict[str, Any]):
        super().__init__()
        self.key = key
        self.title_text = title
        self.description = description
        self.options = SECTIONS.get(key, [])
        self.values = dict(values)
        for option in self.options:
            self.values.setdefault(option["id"], option.get("default"))
            legacy_index = option.get("legacy_index")
            if legacy_index is not None and str(legacy_index) in values and option["id"] not in values:
                self.values[option["id"]] = values[str(legacy_index)]

    def compose(self) -> ComposeResult:
        with Vertical(id="settings-frame"):
            yield Static(self.title_text)
            yield Static(self.description, classes="hint")
            with Horizontal(id="settings-layout"):
                yield ListView(*(ListItem(Label("")) for _ in self.options), id="settings-list")
                yield Static("", id="settings-preview")
            with Horizontal(id="settings-actions"):
                yield Button("Save", id="save", variant="primary")
                yield Button("Reset section", id="reset")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self.refresh_rows()
        listing = self.query_one("#settings-list", ListView)
        if self.options:
            listing.index = 0
            self.update_preview(0)

    def refresh_rows(self) -> None:
        listing = self.query_one("#settings-list", ListView)
        for index, option in enumerate(self.options):
            value = self.values.get(option["id"], option.get("default"))
            listing.children[index].query_one(Label).update(
                f"{option['label']}    [{_display_value(option, value)}]"
            )

    def update_preview(self, index: int) -> None:
        if not self.options or index >= len(self.options):
            return
        option = self.options[index]
        value = self.values.get(option["id"], option.get("default"))
        self.query_one("#settings-preview", Static).update(
            f"{option['label']}\n\n{option.get('description', self.description)}\n\n"
            f"Current value:\n{_display_value(option, value)}\n\n"
            "Enter: edit selected option\nEsc: return"
        )

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view.id == "settings-list" and event.list_view.index is not None:
            self.update_preview(event.list_view.index)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "settings-list" or event.list_view.index is None:
            return
        index = event.list_view.index
        option = self.options[index]
        self.app.push_screen(
            SettingValueScreen(option, self.values.get(option["id"], option.get("default"))),
            callback=lambda value, selected=option: self.set_value(selected, value),
        )

    def set_value(self, option: dict[str, Any], value: Any) -> None:
        if value is None:
            return
        self.values[option["id"]] = value
        self.refresh_rows()
        index = self.query_one("#settings-list", ListView).index or 0
        self.update_preview(index)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "reset":
            for option in self.options:
                self.values[option["id"]] = option.get("default")
            self.refresh_rows()
            index = self.query_one("#settings-list", ListView).index or 0
            self.update_preview(index)
        elif event.button.id == "save":
            result = dict(self.values)
            for option in self.options:
                legacy_index = option.get("legacy_index")
                if legacy_index is not None:
                    result[str(legacy_index)] = self.values.get(option["id"], option.get("default"))
            self.dismiss(result)
