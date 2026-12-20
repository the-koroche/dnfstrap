"""Textual configuration editor. All host inspection is read-only; no installation actions run here."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import json
import shutil
import subprocess

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static, TabbedContent, TabPane, TextArea
from .config import build_config, dump_config, write_config


def discover_disks() -> list[dict[str, Any]]:
    """Read whole-disk metadata using lsblk; never changes block devices."""
    lsblk = shutil.which("lsblk")
    if not lsblk:
        return []
    result = subprocess.run([lsblk, "--json", "--bytes", "--output",
        "PATH,TYPE,SIZE,MODEL,SERIAL,WWN,RO"], check=True, capture_output=True, text=True, timeout=5)
    found = []
    for item in json.loads(result.stdout).get("blockdevices", []):
        if item.get("type") == "disk" and item.get("path") and item.get("ro") is not True:
            found.append({"device": item["path"], "identity": item.get("wwn") or item.get("serial") or item["path"],
                          "model": (item.get("model") or "").strip(), "size_bytes": int(item.get("size") or 0)})
    return found


def parse_manual_partitions(text: str) -> list[dict[str, str]]:
    """Parse MOUNTPOINT SIZE FILESYSTEM lines; e.g. /boot/efi 1GiB vfat."""
    result = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 3:
            raise ValueError(f"Line {number}: expected MOUNTPOINT SIZE FILESYSTEM")
        mount, size, fs = parts
        if not mount.startswith("/") or ".." in mount.split("/"):
            raise ValueError(f"Line {number}: invalid mountpoint")
        if size.lower() != "rest" and not size.lower().endswith(("gib", "mib")):
            raise ValueError(f"Line {number}: size must be GiB, MiB, or rest")
        if fs not in {"ext4", "btrfs", "xfs", "vfat", "swap"}:
            raise ValueError(f"Line {number}: unsupported filesystem")
        result.append({"mountpoint": mount, "size": size, "filesystem": fs})
    if not result or not any(p["mountpoint"] == "/" for p in result):
        raise ValueError("Manual layout must include a root (/) partition.")
    return result


def value(widget: Select, default: str) -> str:
    return default if widget.value is Select.BLANK else str(widget.value)


class DnfstrapApp(App[None]):
    TITLE = "dnfstrap"
    SUB_TITLE = "Fedora installation configuration"
    CSS = """
    Screen { background: $surface; }
    .page { padding: 1 2; height: 1fr; overflow-y: auto; }
    .field-label { margin-top: 1; color: $text-muted; }
    Input, Select, TextArea { margin-bottom: 1; }
    #packages, #manual-partitions { height: 1fr; min-height: 7; }
    #preview { height: 1fr; border: round $primary; padding: 1; overflow: auto; }
    .actions { height: auto; padding: 1 2; background: $panel; }
    .hint { color: $text-muted; margin-bottom: 1; }
    """
    BINDINGS = [("ctrl+g", "generate", "Generate YAML"), ("ctrl+q", "quit", "Quit")]

    def __init__(self):
        super().__init__()
        self.disks: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="general"):
            with TabPane("General", id="general"):
                with VerticalScroll(classes="page"):
                    yield Label("Profile", classes="field-label")
                    yield Select([("TTY minimal (default)", "tty-minimal")], value="tty-minimal", allow_blank=False, id="profile")
                    yield Label("Hostname", classes="field-label"); yield Input(value="fedora", id="hostname")
                    yield Label("Timezone", classes="field-label"); yield Input(value="UTC", id="timezone")
                    yield Label("Locale", classes="field-label"); yield Input(value="en_US.UTF-8", id="locale")
            with TabPane("Storage", id="storage"):
                with VerticalScroll(classes="page"):
                    yield Label("Target disk", classes="field-label")
                    yield Select([], prompt="Select a disk", allow_blank=True, id="disk")
                    yield Button("Rescan disks", id="rescan")
                    yield Label("Partitioning", classes="field-label")
                    yield Select([("Guided", "guided"), ("Manual", "manual")], value="guided", allow_blank=False, id="partition-mode")
                    yield Label("Partition table", classes="field-label")
                    yield Select([("GPT", "gpt"), ("MBR / DOS", "mbr")], value="gpt", allow_blank=False, id="partition-table")
                    yield Label("Guided layout", classes="field-label")
                    yield Select([("EFI + root", "efi-root"), ("EFI + root + home", "efi-root-home"), ("EFI + swap + root", "efi-swap-root")], value="efi-root", allow_blank=False, id="layout")
                    yield Label("Root filesystem", classes="field-label")
                    yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs")], value="btrfs", allow_blank=False, id="filesystem")
                    yield Label("Swap", classes="field-label")
                    yield Select([("None", "none"), ("Swap partition", "partition"), ("Swap file", "file")], value="none", allow_blank=False, id="swap")
                    yield Label("Disk encryption", classes="field-label")
                    yield Select([("Disabled", "none"), ("LUKS2", "luks2")], value="none", allow_blank=False, id="encryption")
                    yield Label("Volume management", classes="field-label")
                    yield Select([("No LVM", "none"), ("LVM", "lvm")], value="none", allow_blank=False, id="lvm")
                    yield Label("Manual partitions: MOUNTPOINT SIZE FILESYSTEM", classes="field-label")
                    yield TextArea("# Example (UEFI):\n/boot/efi 1GiB vfat\n/ rest btrfs\n", id="manual-partitions")
                    yield Static("lsblk discovery is read-only. This TUI does not partition, format, encrypt, or mount disks.", classes="hint")
            with TabPane("Users", id="users"):
                with VerticalScroll(classes="page"):
                    yield Label("Primary username", classes="field-label"); yield Input(placeholder="username", id="username")
                    yield Label("Full name (optional)", classes="field-label"); yield Input(placeholder="Full Name", id="full-name")
                    yield Label("Supplementary groups", classes="field-label"); yield Input(value="wheel", id="groups")
                    yield Label("Root account", classes="field-label")
                    yield Select([("Locked (recommended)", "locked"), ("Enable root", "enabled")], value="locked", allow_blank=False, id="root-account")
                    yield Static("Passwords are not written to YAML. The installer will securely prompt for user and optional root passwords.", classes="hint")
            with TabPane("Boot", id="boot"):
                with VerticalScroll(classes="page"):
                    yield Label("Firmware mode", classes="field-label")
                    yield Select([("UEFI", "uefi"), ("Legacy BIOS", "bios")], value="uefi", allow_blank=False, id="boot-mode")
                    yield Label("Bootloader", classes="field-label")
                    yield Select([("GRUB", "grub"), ("systemd-boot", "systemd-boot")], value="grub", allow_blank=False, id="bootloader")
                    yield Label("Secure Boot", classes="field-label")
                    yield Select([("Automatic", "auto"), ("Enabled", "enabled"), ("Disabled", "disabled")], value="auto", allow_blank=False, id="secure-boot")
            with TabPane("Packages", id="packages-tab"):
                with Vertical(classes="page"):
                    yield Label("Additional packages", classes="field-label")
                    yield TextArea("vim\ngit\ncurl\n", show_line_numbers=True, id="packages")
            with TabPane("Audio", id="audio-tab"):
                with Vertical(classes="page"):
                    yield Label("Audio provider", classes="field-label")
                    yield Select([("PipeWire", "pipewire"), ("PulseAudio", "pulseaudio"), ("None", "none")], value="pipewire", allow_blank=False, id="audio")
            with TabPane("Review / YAML", id="review"):
                with Vertical(classes="page"):
                    yield Static("Review the declarative configuration. No passwords or destructive commands are included.", classes="hint")
                    yield Static("", id="preview")
        with Horizontal(classes="actions"):
            yield Button("Refresh preview", id="refresh")
            yield Button("Generate dnfstrap.yaml", id="generate", variant="primary")
            yield Button("Quit", id="quit")
        yield Footer()

    def on_mount(self):
        self.rescan_disks()
        self.refresh_preview()

    def rescan_disks(self):
        selector = self.query_one("#disk", Select)
        try:
            self.disks = discover_disks()
            selector.set_options([(f'{d["device"]} — {d["model"] or "Unknown"} — {d["size_bytes"] / 1024**3:.1f} GiB', d["device"]) for d in self.disks])
            self.notify(f"Found {len(self.disks)} disk(s)", title="Read-only disk scan")
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            self.disks = []; selector.set_options([])
            self.notify(f"Disk scan failed: {exc}", title="Warning", severity="warning")

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "rescan": self.rescan_disks(); self.refresh_preview()
        elif event.button.id == "refresh": self.refresh_preview()
        elif event.button.id == "generate": self.action_generate()
        elif event.button.id == "quit": self.exit()

    def on_input_changed(self, event: Input.Changed): self.refresh_preview()
    def on_text_area_changed(self, event: TextArea.Changed): self.refresh_preview()
    def on_select_changed(self, event: Select.Changed): self.refresh_preview()

    def collect_config(self) -> dict[str, Any]:
        disk_path = value(self.query_one("#disk", Select), "")
        selected = next((d for d in self.disks if d["device"] == disk_path), None)
        mode = value(self.query_one("#partition-mode", Select), "guided")
        manual = parse_manual_partitions(self.query_one("#manual-partitions", TextArea).text) if mode == "manual" else []
        enc = value(self.query_one("#encryption", Select), "none") == "luks2"
        lvm = value(self.query_one("#lvm", Select), "none") == "lvm"
        packages = [x.strip() for x in self.query_one("#packages", TextArea).text.splitlines() if x.strip() and not x.strip().startswith("#")]
        username = self.query_one("#username", Input).value.strip()
        groups = [x.strip() for x in self.query_one("#groups", Input).value.split(",") if x.strip()]
        return build_config(
            profile=value(self.query_one("#profile", Select), "tty-minimal"),
            hostname=self.query_one("#hostname", Input).value,
            timezone=self.query_one("#timezone", Input).value,
            locale=self.query_one("#locale", Input).value,
            packages=packages, audio=value(self.query_one("#audio", Select), "pipewire"),
            disk={"device": disk_path or None, "identity": selected["identity"] if selected else None,
                  "model": selected["model"] if selected else None, "size_bytes": selected["size_bytes"] if selected else None},
            partitioning={
                "mode": mode, "table": value(self.query_one("#partition-table", Select), "gpt"),
                "layout": value(self.query_one("#layout", Select), "efi-root"),
                "filesystem": value(self.query_one("#filesystem", Select), "btrfs"),
                "swap": value(self.query_one("#swap", Select), "none"),
                "encryption": {"enabled": enc, "type": "luks2", "password": {"source": "prompt"}},
                "lvm": {"enabled": lvm, "volume_group": "fedora"},
                "manual_partitions": manual,
            },
            boot={"mode": value(self.query_one("#boot-mode", Select), "uefi"),
                  "loader": value(self.query_one("#bootloader", Select), "grub"),
                  "secure_boot": value(self.query_one("#secure-boot", Select), "auto")},
            user={
                "root": {"enabled": value(self.query_one("#root-account", Select), "locked") == "enabled",
                         "password": {"source": "prompt"}},
                "accounts": ([{"username": username, "full_name": self.query_one("#full-name", Input).value.strip() or None,
                               "groups": groups, "password": {"source": "prompt"}}] if username else []),
            })

    def refresh_preview(self):
        try: self.query_one("#preview", Static).update(dump_config(self.collect_config()))
        except (ValueError, LookupError) as exc: self.query_one("#preview", Static).update(f"Configuration needs attention:\n{exc}")

    def action_generate(self):
        try:
            config = self.collect_config()
            if not config["storage"]["disk"]["device"]: raise ValueError("Select a target disk.")
            if not config["users"]["accounts"]: raise ValueError("Enter a primary username.")
            path = write_config(config, Path.cwd() / "dnfstrap.yaml")
            self.notify(f"Configuration written to {path}", title="YAML generated")
        except (ValueError, OSError) as exc:
            self.notify(str(exc), title="Cannot generate configuration", severity="error")


def main():
    DnfstrapApp().run()


if __name__ == "__main__":
    main()
