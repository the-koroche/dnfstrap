"""Archinstall-inspired Textual interface for dnfstrap.

The UI is intentionally configuration-only: it discovers block devices read-only
and never partitions, formats, mounts, or installs anything.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import shutil
import subprocess

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (
    Button, Footer, Header, Input, Label, ListItem, ListView, Select,
    Static, TextArea,
)

from .config import build_config, dump_config, write_config, write_credentials
from .authentication_screens import AuthenticationMenuScreen, PasswordEntryScreen
from .disk_screens import DiskConfigurationScreen
from .settings_screens import SECTIONS, SettingsMenuScreen


def discover_disks() -> list[dict[str, Any]]:
    """Read disk and partition metadata using lsblk; never modify block devices."""
    lsblk = shutil.which("lsblk")
    if not lsblk:
        return []
    result = subprocess.run(
        [lsblk, "--json", "--bytes", "--output",
         "PATH,TYPE,SIZE,MODEL,SERIAL,WWN,RO,FSTYPE,PARTTYPE,MOUNTPOINTS"],
        check=True, capture_output=True, text=True, timeout=5,
    )
    found: list[dict[str, Any]] = []
    for item in json.loads(result.stdout).get("blockdevices", []):
        if item.get("type") != "disk" or not item.get("path") or item.get("ro") in (True, 1, "1"):
            continue
        partitions = []
        for part in item.get("children") or []:
            if part.get("type") == "part":
                partitions.append({
                    "device": part.get("path"),
                    "size_bytes": int(part.get("size") or 0),
                    "filesystem": part.get("fstype"),
                    "mountpoints": part.get("mountpoints") or [],
                    "parttype": part.get("parttype"),
                })
        found.append({
            "device": item["path"],
            "identity": item.get("wwn") or item.get("serial") or item["path"],
            "model": (item.get("model") or "").strip(),
            "size_bytes": int(item.get("size") or 0),
            "partitions": partitions,
        })
    return found


def parse_manual_partitions(text: str) -> list[dict[str, Any]]:
    """Parse DEVICE MOUNTPOINT SIZE FILESYSTEM [FLAGS] partition rows."""
    result, devices, mounts = [], set(), set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) not in (4, 5):
            raise ValueError(f"Line {number}: expected DEVICE MOUNTPOINT SIZE FILESYSTEM [FLAGS]")
        device, mount, size, fs = parts[:4]
        flags = parts[4].split(",") if len(parts) == 5 else []
        if not (device.startswith("/dev/") or device == "new") or (device != "new" and device in devices):
            raise ValueError(f"Line {number}: invalid or duplicate device")
        if (mount != "none" and (not mount.startswith("/") or ".." in mount.split("/"))) or (mount in mounts and mount != "none"):
            raise ValueError(f"Line {number}: invalid or duplicate mountpoint")
        if size.lower() not in {"existing", "rest"} and not size.lower().endswith(("kib", "mib", "gib", "tib")):
            raise ValueError(f"Line {number}: size must use KiB, MiB, GiB, TiB, rest, or existing")
        if fs not in {"ext4", "btrfs", "xfs", "vfat", "swap", "ntfs", "exfat", "unknown"}:
            raise ValueError(f"Line {number}: unsupported filesystem")
        if not set(flags).issubset({"esp", "boot", "xbootldr", "format", "noformat", "compress", "nodatacow"}):
            raise ValueError(f"Line {number}: unsupported partition flag")
        if device != "new":
            devices.add(device)
        if mount != "none":
            mounts.add(mount)
        result.append({
            "device": device, "mountpoint": mount, "size": size,
            "filesystem": fs, "flags": flags,
        })
    if not result or not any(p["mountpoint"] == "/" for p in result):
        raise ValueError("Partition layout must include a root (/) mountpoint.")
    if sum(p["size"].lower() == "rest" for p in result) > 1:
        raise ValueError("Only one partition may consume the remaining space.")
    return result


MENU: list[tuple[str, str, str]] = [
    ("language", "Installer language", "Choose the language used by dnfstrap. This is independent of the installed system locale."),
    ("locales", "Locales", "Configure the installed system locale and keyboard layout."),
    ("repositories", "Mirrors and repositories", "Configure Fedora repositories and repository selection."),
    ("disk", "Disk configuration", "Select a target disk, choose a guided layout, or edit partitions manually."),
    ("swap", "Swap", "Configure zram, a swap partition, or a swap file."),
    ("boot", "Bootloader", "Choose firmware mode, bootloader, and boot options."),
    ("kernels", "Kernels", "Choose Fedora kernel packages."),
    ("firmware", "Additional firmware", "Select optional firmware packages."),
    ("hostname", "Hostname", "Set the installed system hostname."),
    ("authentication", "Authentication", "Configure root access and regular user accounts."),
    ("profile", "Profile", "Choose a base system or desktop profile."),
    ("applications", "Applications", "Configure audio, printing, Bluetooth, firewall, and power management."),
    ("network", "Network configuration", "Choose automatic or manual network configuration."),
    ("dnf", "DNF", "Configure DNF behavior and repository handling."),
    ("packages", "Additional packages", "Select additional RPM packages."),
    ("timezone", "Timezone", "Set the system timezone."),
    ("ntp", "Automatic time sync (NTP)", "Enable or disable automatic time synchronization."),
    ("save", "Save configuration", "Write the current declarative configuration to YAML."),
    ("install", "Install", "Review the plan. Actual system installation is not implemented yet."),
    ("abort", "Abort", "Exit dnfstrap."),
]


FIELD_SPECS: dict[str, list[tuple[str, str, Any, Any]]] = {
    "language": [("Installer language", "select", [("English", "en"), ("Русский", "ru")], "en")],
    "locales": [
        ("System locale", "select", [("English (US)", "en_US.UTF-8"), ("English (UK)", "en_GB.UTF-8"), ("Russian", "ru_RU.UTF-8")], "en_US.UTF-8"),
        ("Keyboard layout", "input", None, "us"),
    ],
    "repositories": [
        ("Enable updates repository", "select", [("Yes", "true"), ("No", "false")], "true"),
        ("Enable third-party repositories", "select", [("Yes", "true"), ("No", "false")], "false"),
    ],
    "swap": [
        ("Swap type", "select", [("zram", "zram"), ("Partition", "partition"), ("Swap file", "file"), ("Disabled", "none")], "zram"),
        ("Swap size (for file/zram)", "input", None, "8GiB"),
        ("Compression algorithm", "select", [("zstd", "zstd"), ("lz4", "lz4"), ("lzo-rle", "lzo-rle")], "zstd"),
    ],
    "boot": [
        ("Firmware mode", "select", [("UEFI", "uefi"), ("BIOS", "bios")], "uefi"),
        ("Bootloader", "select", [("GRUB", "grub"), ("systemd-boot", "systemd-boot")], "grub"),
        ("Secure Boot", "select", [("Automatic", "auto"), ("Enabled", "enabled"), ("Disabled", "disabled")], "auto"),
    ],
    "kernels": [("Kernel packages (one per line)", "textarea", None, "kernel\nkernel-core\nkernel-modules")],
    "firmware": [("Firmware packages (one per line)", "textarea", None, "")],
    "hostname": [("Hostname", "input", None, "fedora")],
    "authentication": [
        ("Regular users (username|full name|groups; one per line)", "textarea", None, ""),
        ("Root account", "select", [("Locked", "locked"), ("Enabled", "enabled")], "locked"),
            ],
    "profile": [
        ("System profile", "select", [("Minimal / TTY", "minimal"), ("Workstation", "workstation"), ("Server", "server"), ("Custom", "custom")], "minimal"),
        ("Desktop environment", "select", [("None", "none"), ("GNOME", "gnome"), ("KDE Plasma", "kde"), ("XFCE", "xfce")], "none"),
    ],
    "applications": [
        ("Audio", "select", [("PipeWire", "pipewire"), ("PulseAudio", "pulseaudio"), ("None", "none")], "pipewire"),
        ("CUPS printing", "select", [("Disabled", "false"), ("Enabled", "true")], "false"),
        ("Bluetooth", "select", [("Disabled", "false"), ("Enabled", "true")], "false"),
        ("Firewall", "select", [("firewalld", "firewalld"), ("Disabled", "none")], "firewalld"),
        ("Power management", "select", [("Default", "default"), ("Tuned", "tuned"), ("Power-profiles-daemon", "power-profiles-daemon")], "default"),
    ],
    "network": [
        ("Network configuration", "select", [("NetworkManager + DHCP", "dhcp"), ("Manual", "manual"), ("Leave untouched", "none")], "dhcp"),
        ("Interface (manual mode)", "input", None, ""),
        ("IPv4 address / prefix", "input", None, ""),
        ("Gateway", "input", None, ""),
        ("DNS servers", "input", None, ""),
    ],
    "dnf": [
        ("Parallel downloads", "input", None, "8"),
        ("Fastest mirror", "select", [("Enabled", "true"), ("Disabled", "false")], "true"),
        ("Keep downloaded packages", "select", [("Enabled", "true"), ("Disabled", "false")], "false"),
        ("Install weak dependencies", "select", [("Enabled", "true"), ("Disabled", "false")], "true"),
    ],
    "packages": [("Additional RPM packages (one per line)", "textarea", None, "vim\ngit\ncurl")],
    "timezone": [("Timezone", "input", None, "UTC")],
    "ntp": [("Automatic time synchronization", "select", [("Enabled", "true"), ("Disabled", "false")], "true")],
}


class EditorScreen(ModalScreen[dict[str, Any] | None]):
    """Reusable Archinstall-style submenu with form fields and a preview footer."""

    BINDINGS = [("escape", "cancel", "Back")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    CSS = """
    EditorScreen { align: center middle; }
    #editor-frame { width: 90%; height: 90%; border: round $primary; background: $surface; padding: 1 2; }
    #editor-fields { height: 1fr; }
    .editor-label { color: $text-muted; margin-top: 1; }
    .editor-actions { height: auto; dock: bottom; padding-top: 1; }
    """

    def __init__(self, key: str, title: str, description: str, values: dict[str, Any]):
        super().__init__()
        self.key = key
        self.title_text = title
        self.description = description
        self.values = values

    def compose(self) -> ComposeResult:
        with Vertical(id="editor-frame"):
            yield Static(self.title_text, id="editor-title")
            yield Static(self.description, classes="hint")
            with VerticalScroll(id="editor-fields"):
                if self.key == "disk":
                    yield from self.disk_fields()
                else:
                    for index, (label, kind, options, default) in enumerate(FIELD_SPECS.get(self.key, [])):
                        yield Label(label, classes="editor-label")
                        current = self.values.get(str(index), default)
                        widget_id = f"field-{index}"
                        if kind == "select":
                            yield Select(options, value=str(current), allow_blank=False, id=widget_id)
                        elif kind == "textarea":
                            yield TextArea(str(current), id=widget_id)
                        else:
                            yield Input(value=str(current), password=kind == "password", id=widget_id)
            with Horizontal(classes="editor-actions"):
                yield Button("Save", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def disk_fields(self) -> ComposeResult:
        disks = self.values.get("disks", [])
        selected_disk = self.values.get("disk_device", Select.NULL)
        options = [(f'{d["device"]} — {d["model"] or "Unknown"} — {d["size_bytes"] / 1024**3:.1f} GiB', d["device"]) for d in disks]
        options.append(("Use existing root mountpoint", "@mountpoint"))
        yield Label("Target disk", classes="editor-label")
        valid_values = [value for _, value in options]
        if selected_disk not in valid_values:
            selected_disk = Select.NULL
        yield Select(options, value=selected_disk, allow_blank=True, prompt="Select disk", id="disk-device")
        yield Label("Partitioning mode", classes="editor-label")
        yield Select([("Guided", "guided"), ("Manual", "manual"), ("Use existing mountpoint", "mountpoint")], value=self.values.get("partition_mode", "guided"), allow_blank=False, id="partition-mode")
        yield Label("Partition table", classes="editor-label")
        yield Select([("GPT", "gpt"), ("MBR / DOS", "mbr")], value=self.values.get("partition_table", "gpt"), allow_blank=False, id="partition-table")
        yield Label("Guided layout", classes="editor-label")
        yield Select([("EFI + root", "efi-root"), ("EFI + root + home", "efi-root-home"), ("EFI + swap + root", "efi-swap-root")], value=self.values.get("layout", "efi-root"), allow_blank=False, id="layout")
        yield Label("Root filesystem", classes="editor-label")
        yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs")], value=self.values.get("filesystem", "btrfs"), allow_blank=False, id="filesystem")
        yield Label("Btrfs compression", classes="editor-label")
        yield Select([("zstd", "zstd"), ("lzo", "lzo"), ("None", "none")], value=self.values.get("compression", "zstd"), allow_blank=False, id="compression")
        yield Label("Btrfs snapshots", classes="editor-label")
        yield Select([("None", "none"), ("Snapper", "snapper")], value=self.values.get("snapshots", "none"), allow_blank=False, id="snapshots")
        yield Label("Disk encryption", classes="editor-label")
        yield Select([("Disabled", "none"), ("LUKS2", "luks2")], value=self.values.get("encryption", "none"), allow_blank=False, id="encryption")
        yield Label("LVM", classes="editor-label")
        yield Select([("Disabled", "none"), ("LVM inside encryption", "lvm")], value=self.values.get("lvm", "none"), allow_blank=False, id="lvm")
        yield Label("Existing root mountpoint", classes="editor-label")
        yield Input(value=self.values.get("mount_root", "/mnt/sysroot"), id="mount-root")
        yield Label("Manual partition plan — DEVICE MOUNTPOINT SIZE FILESYSTEM [FLAGS]", classes="editor-label")
        yield TextArea(self.values.get("partitions", "# /dev/vda1 /boot/efi 1GiB vfat esp,format\n# /dev/vda2 / rest btrfs format\n"), id="partitions")
        yield Static("Disk discovery is read-only. This screen only edits a proposed plan; it never repartitions or formats a device.", classes="hint")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        if event.button.id != "save":
            return
        result: dict[str, Any] = {}
        try:
            if self.key == "disk":
                result = {
                    "disk_device": self.query_one("#disk-device", Select).value,
                    "partition_mode": self.query_one("#partition-mode", Select).value,
                    "partition_table": self.query_one("#partition-table", Select).value,
                    "layout": self.query_one("#layout", Select).value,
                    "filesystem": self.query_one("#filesystem", Select).value,
                    "compression": self.query_one("#compression", Select).value,
                    "snapshots": self.query_one("#snapshots", Select).value,
                    "encryption": self.query_one("#encryption", Select).value,
                    "lvm": self.query_one("#lvm", Select).value,
                    "mount_root": self.query_one("#mount-root", Input).value.strip(),
                    "partitions": self.query_one("#partitions", TextArea).text,
                }
                if result["partition_mode"] == "manual":
                    parse_manual_partitions(result["partitions"])
            else:
                for index, (label, kind, options, default) in enumerate(FIELD_SPECS.get(self.key, [])):
                    widget_id = f"field-{index}"
                    if kind == "select":
                        result[str(index)] = str(self.query_one(f"#{widget_id}", Select).value)
                    elif kind == "textarea":
                        result[str(index)] = self.query_one(f"#{widget_id}", TextArea).text
                    else:
                        result[str(index)] = self.query_one(f"#{widget_id}", Input).value
        except (ValueError, LookupError) as exc:
            self.notify(str(exc), title="Invalid configuration", severity="error")
            return
        self.dismiss(result)


class DnfstrapApp(App[None]):
    TITLE = "dnfstrap"
    SUB_TITLE = "Fedora system installer"
    CSS = """
    Screen { background: $surface; }
    #main-layout { height: 1fr; }
    #menu-pane { width: 42%; min-width: 34; border: round $primary; margin: 1 0 1 1; padding: 1; }
    #detail-pane { width: 1fr; border: round $primary; margin: 1 1 1 0; padding: 1 2; }
    #menu-title { text-style: bold; padding-bottom: 1; }
    #menu { height: 1fr; }
    #detail-title { text-style: bold; color: $accent; padding-bottom: 1; }
    #detail-description { color: $text-muted; padding-bottom: 1; }
    #preview { border-top: solid $primary; padding-top: 1; height: 1fr; overflow: auto; }
    .hint { color: $text-muted; }
    ListView > ListItem { padding: 0 1; }
    ListView > ListItem.--highlight { background: $accent 20%; }
    """

    BINDINGS = [
        ("ctrl+s", "save_config", "Save"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.disks: list[dict[str, Any]] = []
        self.settings: dict[str, dict[str, Any]] = {}
        self.credentials: dict[str, str] = {}
        self.credentials_file: str | None = None
        self._menu = MENU

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main-layout"):
            with Vertical(id="menu-pane"):
                yield Static("Installation configuration", id="menu-title")
                yield ListView(
                    *(ListItem(Static(f"{label}")) for _, label, _ in self._menu),
                    id="menu",
                )
            with Vertical(id="detail-pane"):
                yield Static("Welcome to dnfstrap", id="detail-title")
                yield Static("Select an item and press Enter to configure it.", id="detail-description")
                yield Static("", id="preview")
        yield Footer()

    def on_mount(self) -> None:
        try:
            self.disks = discover_disks()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            self.notify(f"Disk discovery failed: {exc}", severity="warning")
        menu = self.query_one("#menu", ListView)
        menu.index = 0
        self.refresh_menu_labels()
        self.update_detail(0)

    def refresh_menu_labels(self) -> None:
        menu = self.query_one("#menu", ListView)
        for index, (key, label, _) in enumerate(self._menu):
            configured = key in self.settings
            marker = "✓" if configured else ("!" if key == "disk" else " ")
            menu.children[index].query_one(Static).update(f"{marker}  {label}")

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        index = event.list_view.index
        if event.list_view.id == "menu" and index is not None:
            self.update_detail(index)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        index = event.list_view.index
        if event.list_view.id == "menu" and index is not None:
            self.open_item(index)

    def update_detail(self, index: int) -> None:
        key, label, description = self._menu[index]
        self.query_one("#detail-title", Static).update(label)
        self.query_one("#detail-description", Static).update(description)
        self.query_one("#preview", Static).update(self.preview_for(key))

    def preview_for(self, key: str) -> str:
        data = self.settings.get(key, {})
        if key == "disk":
            device = data.get("disk_device", "Not selected")
            mode = data.get("partition_mode", "guided")
            return f"Target: {device}\nMode: {mode}\nFilesystem: {data.get('filesystem', 'btrfs')}\nEncryption: {data.get('encryption', 'none')}\n\nDisk operations are not executed."
        if key == "authentication":
            users = data.get("users", [])
            lines = [
                f"Root account: {'enabled' if data.get('root_enabled') else 'locked'}",
                f"Regular users: {len(users)}",
            ]
            lines.extend(
                f"  {user.get('username')} — {'sudo' if user.get('sudo') else 'regular'}"
                for user in users
            )
            u2f = data.get("u2f", {})
            lines.append(f"U2F: {'configured' if u2f.get('enabled') else 'disabled'}")
            return "\\n".join(lines)
        if key in SECTIONS:
            lines = []
            for option in SECTIONS[key]:
                value = data.get(option["id"], option.get("default"))
                if option["kind"] == "multi":
                    shown = ", ".join(value) if value else "None"
                elif option["kind"] == "textarea":
                    count = len([line for line in str(value or "").splitlines() if line.strip()])
                    shown = f"{count} entries" if count else "Not set"
                elif option["kind"] == "select":
                    shown = next((label for label, item in option["choices"] if item == value), str(value))
                else:
                    shown = str(value) if value not in (None, "") else "Not set"
                lines.append(f"{option['label']}: {shown}")
            return "\\n".join(lines)
        if key in {"save", "install", "abort"}:
            return {
                "save": "Writes dnfstrap.yaml to the current directory.",
                "install": "Installation backend is not implemented. No system changes will be made.",
                "abort": "Exit the installer.",
            }[key]
        if not data:
            defaults = {
                "language": "English",
                "locales": "en_US.UTF-8",
                "hostname": "fedora",
                "profile": "Minimal / TTY",
                "ntp": "Enabled",
                "timezone": "UTC",
            }
            return f"Current value: {defaults.get(key, 'Default')}"
        lines = []
        for index, (label, kind, options, default) in enumerate(FIELD_SPECS.get(key, [])):
            value = data.get(str(index), default)
            if kind == "textarea":
                value = f"{len([line for line in str(value).splitlines() if line.strip()])} entries"
            lines.append(f"{label}: {value}")
        return "\n".join(lines) or "No options configured."

    def open_item(self, index: int) -> None:
        key, label, description = self._menu[index]
        if key == "abort":
            self.exit()
            return
        if key == "save":
            self.action_save_config()
            return
        if key == "install":
            self.notify("Installation backend is not implemented; no system changes were made.", title="Preview only", severity="warning")
            return
        values = dict(self.settings.get(key, {}))
        if key == "authentication":
            self.push_screen(
                AuthenticationMenuScreen(values, self.credentials),
                callback=self.on_authentication_result,
            )
            return
        if key == "disk":
            self.push_screen(
                DiskConfigurationScreen(values, self.disks),
                callback=lambda result: self.on_editor_result("disk", result),
            )
            return
        self.push_screen(
            SettingsMenuScreen(key, label, description, values),
            callback=lambda result, selected_key=key: self.on_editor_result(selected_key, result),
        )

    def action_open_selected(self) -> None:
        menu = self.query_one("#menu", ListView)
        if menu.index is not None:
            self.open_item(menu.index)

    def on_editor_result(self, key: str, result: dict[str, Any] | None) -> None:
        if result is None:
            return
        if key == "disk" and "partition_entries" in result:
            rows = []
            for part in result.get("partition_entries", []):
                device = str(part.get("device", "new"))
                mountpoint = str(part.get("mountpoint", "none")) or "none"
                size = str(part.get("size", "existing")).replace(" ", "")
                filesystem = str(part.get("filesystem") or "unknown")
                flags = part.get("flags", [])
                if isinstance(flags, str):
                    flags = [flag.strip() for flag in flags.split(",") if flag.strip()]
                row = f"{device} {mountpoint} {size} {filesystem}"
                if flags:
                    row += " " + ",".join(flags)
                rows.append(row)
            result["partitions"] = "\n".join(rows)
        self.settings[key] = result
        self.refresh_menu_labels()
        current = self.query_one("#menu", ListView).index
        self.update_detail(current if current is not None else 0)

    def on_authentication_result(self, result: dict[str, Any] | None) -> None:
        if result is None:
            return
        self.settings["authentication"] = result["settings"]
        self.credentials = result["credentials"]
        self.refresh_menu_labels()
        current = self.query_one("#menu", ListView).index
        self.update_detail(current if current is not None else 0)

    def action_save_config(self) -> None:
        if self.credentials:
            self.push_screen(
                PasswordEntryScreen("Credentials vault encryption passphrase", minimum_length=12),
                callback=self.save_credentials_and_config,
            )
            return
        self.save_config_files()

    def save_credentials_and_config(self, passphrase: str | None) -> None:
        if passphrase is None:
            self.notify("Save cancelled; credentials were not written.", severity="warning")
            return
        try:
            vault = Path.cwd() / "dnfstrap.credentials"
            write_credentials(self.credentials, vault, passphrase)
            self.credentials_file = vault.name
            self.save_config_files()
        except (ValueError, OSError, ImportError) as exc:
            self.notify(str(exc), title="Cannot save credentials", severity="error")

    def save_config_files(self) -> None:
        try:
            config = self.collect_config()
            destination = Path.cwd() / "dnfstrap.yaml"
            write_config(config, destination)
            self.notify(f"Configuration saved to {destination}", title="Saved")
        except (ValueError, OSError, KeyError) as exc:
            self.notify(str(exc), title="Cannot save configuration", severity="error")

    def collect_config(self) -> dict[str, Any]:
        def get(key: str, index: int, default: str) -> str:
            data = self.settings.get(key, {})
            value = data.get(str(index), default)
            if isinstance(value, list):
                return "\\n".join(str(item) for item in value)
            return str(value)

        disk = self.settings.get("disk", {})
        disk_device = disk.get("disk_device", "")
        if disk_device is Select.NULL or disk_device is None:
            disk_device = ""
        selected_disk = next((item for item in self.disks if item["device"] == disk_device), None)
        mode = disk.get("partition_mode", "guided")
        if disk_device == "@mountpoint":
            mode = "mountpoint"
        partitions = parse_manual_partitions(disk.get("partitions", "")) if mode == "manual" else []
        auth = self.settings.get("authentication", {})
        accounts = []
        for account in auth.get("users", []):
            username = account["username"]
            credential_key = f"user:{username}"
            accounts.append({
                "username": username,
                "groups": list(account.get("groups", [])),
                "sudo": bool(account.get("sudo", False)),
                "password": {
                    "source": "vault" if credential_key in self.credentials else "prompt",
                    **({"key": credential_key} if credential_key in self.credentials else {}),
                },
            })
        root_enabled = bool(auth.get("root_enabled", False))
        root_password = {
            "source": "vault" if "root_password" in self.credentials else ("prompt" if root_enabled else "disabled")
        }
        if "root_password" in self.credentials:
            root_password["key"] = "root_password"
        hostname = get("hostname", 0, "fedora").strip() or "fedora"
        lang = get("language", 0, "en")
        locale = get("locales", 0, "en_US.UTF-8")
        return build_config(
            installer_language=lang,
            hostname=hostname,
            timezone=get("timezone", 0, "UTC"),
            locale=locale,
            keyboard_layout=self.settings.get("locales", {}).get("keymap", "us"),
            locale_encoding=self.settings.get("locales", {}).get("encoding", "UTF-8"),
            console_font=self.settings.get("locales", {}).get("console_font", "default"),
            packages=[p.strip() for p in get("packages", 0, "vim\ngit\ncurl").splitlines() if p.strip()],
            audio=get("applications", 0, "pipewire"),
            disk={
                "device": disk_device if disk_device and disk_device != "@mountpoint" else None,
                "identity": selected_disk["identity"] if selected_disk else None,
                "model": selected_disk["model"] if selected_disk else None,
                "size_bytes": selected_disk["size_bytes"] if selected_disk else None,
            },
            partitioning={
                "mode": mode,
                "table": disk.get("partition_table", "gpt"),
                "layout": disk.get("layout", "efi-root"),
                "filesystem": disk.get("filesystem", "btrfs"),
                "compression": disk.get("compression", "zstd"),
                "snapshots": disk.get("snapshots", "none"),
                "encryption": {
                    "enabled": disk.get("encryption", "none") == "luks2",
                    "type": "luks2",
                    "password": {"source": "prompt"},
                },
                "lvm": {"enabled": disk.get("lvm", "none") == "lvm", "inside_encryption": True, "volume_group": "fedora"},
                "partitions": partitions,
                "mount_root": disk.get("mount_root", "/mnt/sysroot") if mode == "mountpoint" else None,
            },
            swap={"type": get("swap", 0, "zram"), "size": get("swap", 1, "8GiB"), "algorithm": get("swap", 2, "zstd"), "priority": self.settings.get("swap", {}).get("priority", "100")},
            boot={
                "mode": get("boot", 0, "uefi"),
                "loader": get("boot", 1, "grub"),
                "secure_boot": get("boot", 2, "auto"),
                "uki": self.settings.get("boot", {}).get("uki", "false") == "true",
                "removable": self.settings.get("boot", {}).get("removable", "false") == "true",
                "plymouth": self.settings.get("boot", {}).get("plymouth", "false") == "true",
            },
            user={
                "root": {"enabled": root_enabled, "password": root_password},
                "accounts": accounts,
                "credentials_file": self.credentials_file or ("dnfstrap.credentials" if self.credentials else None),
                "u2f": auth.get("u2f", {"enabled": False}),
            },
            network={
                "hostname": hostname,
                "mode": get("network", 0, "dhcp"),
                "interface": get("network", 1, ""),
                "address": get("network", 2, ""),
                "gateway": get("network", 3, ""),
                "dns": get("network", 4, ""),
                "backend": self.settings.get("network", {}).get("backend", "NetworkManager"),
                "wifi_ssid": self.settings.get("network", {}).get("wifi_ssid", ""),
            },
            time_sync=get("ntp", 0, "true") == "true",
            package_options={
                "dnf": True,
                "parallel_downloads": int(get("dnf", 0, "8")),
                "fastest_mirror": get("dnf", 1, "true") == "true",
                "keep_cache": get("dnf", 2, "false") == "true",
                "install_weak_deps": get("dnf", 3, "true") == "true",
                "profile": get("profile", 0, "minimal"),
                "desktop": get("profile", 1, "none"),
                "cups": get("applications", 1, "false") == "true",
                "bluetooth": get("applications", 2, "false") == "true",
                "firewall": get("applications", 3, "firewalld"),
                "power_management": get("applications", 4, "default"),
                "kernels": [x.strip() for x in get("kernels", 0, "kernel\nkernel-core\nkernel-modules").splitlines() if x.strip()],
                "firmware": [x.strip() for x in (get("firmware", 0, "") + "\\n" + self.settings.get("firmware", {}).get("extra_firmware", "")).splitlines() if x.strip()],
                "repositories": self.settings.get("repositories", {}),
                "dnf_color": get("dnf", 4, "true") == "true",
                "dnf_metadata_timer": get("dnf", 5, "86400"),
                "dnf_clean_requirements": get("dnf", 6, "true") == "true",
                "root_password_mode": self.settings.get("authentication", {}).get("root_password", "disabled"),
                "sudo_wheel": self.settings.get("authentication", {}).get("sudo", "true") == "true",
                "ssh_keys": self.settings.get("authentication", {}).get("ssh_keys", ""),
                "graphics_driver": self.settings.get("profile", {}).get("graphics", "auto"),
                "greeter": self.settings.get("profile", {}).get("greeter", "gdm"),
                "ssh_server": self.settings.get("applications", {}).get("ssh_server", "false") == "true",
                "virtualization": self.settings.get("applications", {}).get("virtualization", "false") == "true",
                "fonts": self.settings.get("applications", {}).get("fonts", ""),
                "network_backend": self.settings.get("network", {}).get("backend", "NetworkManager"),
                "wifi_ssid": self.settings.get("network", {}).get("wifi_ssid", ""),
                "locale_encoding": self.settings.get("locales", {}).get("encoding", "UTF-8"),
                "console_font": self.settings.get("locales", {}).get("console_font", "default"),
                "third_party_repositories": self.settings.get("repositories", {}).get("third_party", []),
                "testing_repositories": self.settings.get("repositories", {}).get("testing", "false") == "true",
                "custom_mirrors": self.settings.get("repositories", {}).get("custom_mirrors", ""),
                "custom_repositories": self.settings.get("repositories", {}).get("custom_repositories", ""),
                "repository_gpg_check": self.settings.get("repositories", {}).get("gpg_check", "true") == "true",
            },
        )


def main() -> None:
    DnfstrapApp().run()


if __name__ == "__main__":
    main()
