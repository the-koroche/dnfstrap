"""Interactive, read-only configuration TUI for Fedora installation planning."""
from __future__ import annotations
from pathlib import Path
from typing import Any
import json
import shutil
import subprocess

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static, TabbedContent, TabPane, TextArea
from .config import build_config, dump_config, write_config, write_credentials


def discover_disks() -> list[dict[str, Any]]:
    """Read whole-disk metadata using lsblk; never changes block devices."""
    lsblk = shutil.which("lsblk")
    if not lsblk:
        return []
    result = subprocess.run([lsblk, "--json", "--bytes", "--output",
        "PATH,TYPE,SIZE,MODEL,SERIAL,WWN,RO"], check=True, capture_output=True, text=True, timeout=5)
    found = []
    for item in json.loads(result.stdout).get("blockdevices", []):
        if item.get("type") == "disk" and item.get("path") and item.get("ro") not in (True, 1, "1"):
            found.append({"device": item["path"], "identity": item.get("wwn") or item.get("serial") or item["path"],
                          "model": (item.get("model") or "").strip(), "size_bytes": int(item.get("size") or 0)})
    return found


def parse_manual_partitions(text: str) -> list[dict[str, str]]:
    """Parse MOUNTPOINT SIZE FILESYSTEM lines; e.g. /boot/efi 1GiB vfat."""
    result = []
    seen = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 3:
            raise ValueError(f"Line {number}: expected MOUNTPOINT SIZE FILESYSTEM")
        mount, size, fs = parts
        if not mount.startswith("/") or ".." in mount.split("/") or mount in seen:
            raise ValueError(f"Line {number}: invalid or duplicate mountpoint")
        if size.lower() != "rest" and not size.lower().endswith(("gib", "mib")):
            raise ValueError(f"Line {number}: size must be GiB, MiB, or rest")
        if fs not in {"ext4", "btrfs", "xfs", "vfat", "swap"}:
            raise ValueError(f"Line {number}: unsupported filesystem")
        if size.lower() == "rest" and any(p["size"].lower() == "rest" for p in result):
            raise ValueError("Only one partition may consume the remaining space.")
        seen.add(mount)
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
    BINDINGS = [("ctrl+g", "generate", "Generate files"), ("ctrl+q", "quit", "Quit")]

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
                    yield Label("Partitioning mode", classes="field-label")
                    yield Select([("Guided layout (wipe selected disk)", "guided"),
                                  ("Manual partitioning", "manual"),
                                  ("Use existing mounted system", "pre-mounted")],
                                 value="guided", allow_blank=False, id="partition-mode")
                    yield Label("Partition table", classes="field-label")
                    yield Select([("GPT", "gpt"), ("MBR / DOS", "mbr")], value="gpt", allow_blank=False, id="partition-table")
                    yield Label("Guided layout", classes="field-label")
                    yield Select([("EFI + root", "efi-root"), ("EFI + root + home", "efi-root-home"),
                                  ("EFI + swap + root", "efi-swap-root")], value="efi-root", allow_blank=False, id="layout")
                    yield Label("Root filesystem", classes="field-label")
                    yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs")], value="btrfs", allow_blank=False, id="filesystem")
                    yield Label("Btrfs compression", classes="field-label")
                    yield Select([("None", "none"), ("zstd", "zstd"), ("lzo", "lzo")], value="zstd", allow_blank=False, id="compression")
                    yield Label("Btrfs snapshots", classes="field-label")
                    yield Select([("Disabled", "none"), ("Snapper", "snapper")], value="none", allow_blank=False, id="snapshots")
                    yield Label("Swap", classes="field-label")
                    yield Select([("None", "none"), ("Swap partition", "partition"), ("Swap file", "file")], value="none", allow_blank=False, id="swap")
                    yield Label("Disk encryption", classes="field-label")
                    yield Select([("Disabled", "none"), ("LUKS2", "luks2")], value="none", allow_blank=False, id="encryption")
                    yield Label("Volume management", classes="field-label")
                    yield Select([("No LVM", "none"), ("LVM", "lvm")], value="none", allow_blank=False, id="lvm")
                    yield Label("Add a partition to the manual layout", classes="field-label")
                    yield Input(placeholder="/, /home, /boot/efi", id="partition-mount")
                    yield Input(placeholder="Size: 1GiB, 40GiB, or rest", id="partition-size")
                    yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs"), ("FAT32 / ESP", "vfat"), ("Swap", "swap")], value="btrfs", allow_blank=False, id="partition-fs")
                    yield Button("Add partition", id="add-partition")
                    yield Label("Manual partition list (MOUNTPOINT SIZE FILESYSTEM)", classes="field-label")
                    yield TextArea("# Example (UEFI):\n/boot/efi 1GiB vfat\n/ rest btrfs\n", id="manual-partitions")
                    yield Label("Existing mount root (pre-mounted mode)", classes="field-label")
                    yield Input(value="/mnt/dnfstrap", id="mount-root")
                    yield Static("Manual mode supports mountpoint, size (GiB/MiB/rest), and filesystem. Full partition editing and execution are separate planned stages.", classes="hint")
                    yield Static("Disk discovery is read-only. Guided layouts are only saved as a plan; no disk is modified by this TUI.", classes="hint")
            with TabPane("Users", id="users"):
                with VerticalScroll(classes="page"):
                    yield Label("Primary username", classes="field-label"); yield Input(placeholder="username", id="username")
                    yield Label("Full name (optional)", classes="field-label"); yield Input(placeholder="Full Name", id="full-name")
                    yield Label("Supplementary groups", classes="field-label"); yield Input(value="wheel", id="groups")
                    yield Label("Root account", classes="field-label")
                    yield Select([("Locked (recommended)", "locked"), ("Enable root", "enabled")], value="locked", allow_blank=False, id="root-account")
                    yield Label("User password (optional; leave empty to prompt during installation)", classes="field-label")
                    yield Input(password=True, id="user-password")
                    yield Label("Confirm user password", classes="field-label"); yield Input(password=True, id="user-password-confirm")
                    yield Label("Root password (when root account is enabled)", classes="field-label")
                    yield Input(password=True, id="root-password")
                    yield Label("Confirm root password", classes="field-label"); yield Input(password=True, id="root-password-confirm")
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
                    yield Static("Ordinary configuration contains references only. Secrets, if supplied, are written to a separate encrypted credentials file.", classes="hint")
                    yield Static("", id="preview")
            with TabPane("Credentials", id="credentials"):
                with VerticalScroll(classes="page"):
                    yield Label("LUKS2 passphrase", classes="field-label"); yield Input(password=True, id="luks-password")
                    yield Label("Confirm LUKS2 passphrase", classes="field-label"); yield Input(password=True, id="luks-password-confirm")
                    yield Label("Credentials-file encryption passphrase", classes="field-label"); yield Input(password=True, id="creds-passphrase")
                    yield Label("Confirm credentials-file passphrase", classes="field-label"); yield Input(password=True, id="creds-passphrase-confirm")
                    yield Static("The credentials file is encrypted with a passphrase-derived key (scrypt + Fernet), written with owner-only permissions. Keep the passphrase safe: it cannot be recovered.", classes="hint")
        with Horizontal(classes="actions"):
            yield Button("Refresh preview", id="refresh")
            yield Button("Generate config + credentials", id="generate", variant="primary")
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
        elif event.button.id == "add-partition": self.add_manual_partition()
        elif event.button.id == "refresh": self.refresh_preview()
        elif event.button.id == "generate": self.action_generate()
        elif event.button.id == "quit": self.exit()

    def on_input_changed(self, event: Input.Changed): self.refresh_preview()
    def on_text_area_changed(self, event: TextArea.Changed): self.refresh_preview()

    def add_manual_partition(self):
        mount = self.query_one("#partition-mount", Input).value.strip()
        size = self.query_one("#partition-size", Input).value.strip()
        fs = value(self.query_one("#partition-fs", Select), "btrfs")
        if not mount or not size:
            self.notify("Enter both a mountpoint and a size.", severity="warning")
            return
        line = f"{mount} {size} {fs}"
        editor = self.query_one("#manual-partitions", TextArea)
        existing = [line.strip() for line in editor.text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        try:
            parse_manual_partitions("\\n".join(existing + [line]))
        except ValueError as exc:
            # Incomplete layouts are allowed while editing; validate each new row independently.
            if "must include a root" not in str(exc):
                self.notify(str(exc), title="Invalid partition", severity="error")
                return
            candidate = line.split()
            if len(candidate) != 3 or not candidate[0].startswith("/") or ".." in candidate[0].split("/"):
                self.notify("Invalid mountpoint or partition row.", title="Invalid partition", severity="error")
                return
            if candidate[1].lower() != "rest" and not candidate[1].lower().endswith(("gib", "mib")):
                self.notify("Size must use GiB, MiB, or rest.", title="Invalid partition", severity="error")
                return
            if candidate[2] not in {"ext4", "btrfs", "xfs", "vfat", "swap"}:
                self.notify("Unsupported filesystem.", title="Invalid partition", severity="error")
                return
            if any(row.split()[0] == candidate[0] for row in existing):
                self.notify("That mountpoint already exists.", title="Invalid partition", severity="error")
                return
            if candidate[1].lower() == "rest" and any(row.split()[1].lower() == "rest" for row in existing):
                self.notify("Only one partition may consume the remaining space.", title="Invalid partition", severity="error")
                return
        editor.text = editor.text.rstrip() + "\\n" + line + "\\n"
        self.query_one("#partition-mount", Input).value = ""
        self.query_one("#partition-size", Input).value = ""
        self.notify(f"Added {line}", title="Manual layout")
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
                "compression": value(self.query_one("#compression", Select), "zstd"),
                "snapshots": value(self.query_one("#snapshots", Select), "none"),
                "swap": value(self.query_one("#swap", Select), "none"),
                "encryption": {"enabled": enc, "type": "luks2", "password": {"source": "credentials", "key": "encryption_password"} if enc else {"source": "prompt"}},
                "lvm": {"enabled": lvm, "volume_group": "fedora"},
                "manual_partitions": manual,
                "pre_mounted_root": self.query_one("#mount-root", Input).value.strip() if mode == "pre-mounted" else None,
            },
            boot={"mode": value(self.query_one("#boot-mode", Select), "uefi"),
                  "loader": value(self.query_one("#bootloader", Select), "grub"),
                  "secure_boot": value(self.query_one("#secure-boot", Select), "auto")},
            user={
                "root": {"enabled": value(self.query_one("#root-account", Select), "locked") == "enabled",
                         "password": {"source": "credentials", "key": "root_password"} if value(self.query_one("#root-account", Select), "locked") == "enabled" else {"source": "disabled"}},
                "accounts": ([{"username": username, "full_name": self.query_one("#full-name", Input).value.strip() or None,
                               "groups": groups, "password": {"source": "credentials", "key": "user_password"}}] if username else []),
            })

    def refresh_preview(self):
        try: self.query_one("#preview", Static).update(dump_config(self.collect_config()))
        except (ValueError, LookupError) as exc: self.query_one("#preview", Static).update(f"Configuration needs attention:\n{exc}")

    def action_generate(self):
        try:
            config = self.collect_config()
            if config["storage"]["partitioning"]["mode"] != "pre-mounted" and not config["storage"]["disk"]["device"]:
                raise ValueError("Select a target disk.")
            if config["storage"]["partitioning"]["mode"] == "pre-mounted" and not config["storage"]["partitioning"]["pre_mounted_root"]:
                raise ValueError("Enter the existing mount root.")
            if not config["users"]["accounts"]: raise ValueError("Enter a primary username.")
            user_pw = self.query_one("#user-password", Input).value
            user_confirm = self.query_one("#user-password-confirm", Input).value
            root_enabled = config["users"]["root"]["enabled"]
            root_pw = self.query_one("#root-password", Input).value
            root_confirm = self.query_one("#root-password-confirm", Input).value
            luks_enabled = config["storage"]["partitioning"]["encryption"]["enabled"]
            luks_pw = self.query_one("#luks-password", Input).value
            luks_confirm = self.query_one("#luks-password-confirm", Input).value
            for label, first, second in [("User", user_pw, user_confirm),
                                         ("Root", root_pw, root_confirm),
                                         ("LUKS", luks_pw, luks_confirm)]:
                if first != second: raise ValueError(f"{label} password confirmation does not match.")
            secrets = {}
            if user_pw: secrets["user_password"] = user_pw
            if root_enabled and root_pw: secrets["root_password"] = root_pw
            if luks_enabled:
                if not luks_pw: raise ValueError("Enter a LUKS2 passphrase or disable disk encryption.")
                secrets["encryption_password"] = luks_pw
            if root_enabled and not root_pw:
                raise ValueError("Set a root password or lock the root account.")
            if secrets:
                vault_pw = self.query_one("#creds-passphrase", Input).value
                vault_confirm = self.query_one("#creds-passphrase-confirm", Input).value
                if not vault_pw or vault_pw != vault_confirm:
                    raise ValueError("Set and confirm the credentials-file encryption passphrase.")
                for account in config["users"]["accounts"]:
                    account["password"] = {"source": "credentials", "key": "user_password"} if user_pw else {"source": "prompt"}
                if root_enabled and not root_pw: config["users"]["root"]["password"] = {"source": "prompt"}
                config_path = write_config(config, Path.cwd() / "dnfstrap.yaml")
                creds_path = write_credentials(secrets, Path.cwd() / "dnfstrap.credentials.enc", vault_pw)
                self.notify(f"Created {config_path.name} and {creds_path.name}", title="Configuration saved")
            else:
                config_path = write_config(config, Path.cwd() / "dnfstrap.yaml")
                self.notify(f"Created {config_path.name}; passwords will be requested by installer.", title="Configuration saved")
        except (ValueError, OSError, ImportError) as exc:
            self.notify(str(exc), title="Cannot generate configuration", severity="error")


def main():
    DnfstrapApp().run()


if __name__ == "__main__":
    main()
