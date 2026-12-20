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


USE_MOUNT = "@use-root-mountpoint"


def discover_disks() -> list[dict[str, Any]]:
    """Read disk and partition metadata only; never changes block devices."""
    lsblk = shutil.which("lsblk")
    if not lsblk:
        return []
    result = subprocess.run([lsblk, "--json", "--bytes", "--output",
        "PATH,TYPE,SIZE,MODEL,SERIAL,WWN,RO,FSTYPE,PARTTYPE,MOUNTPOINTS"],
        check=True, capture_output=True, text=True, timeout=5)
    found = []
    for item in json.loads(result.stdout).get("blockdevices", []):
        if item.get("type") != "disk" or not item.get("path") or item.get("ro") in (True, 1, "1"):
            continue
        partitions = []
        for part in item.get("children") or []:
            if part.get("type") == "part":
                partitions.append({
                    "device": part.get("path"), "size_bytes": int(part.get("size") or 0),
                    "filesystem": part.get("fstype"), "mountpoints": part.get("mountpoints") or [],
                    "parttype": part.get("parttype"),
                })
        found.append({"device": item["path"], "identity": item.get("wwn") or item.get("serial") or item["path"],
                      "model": (item.get("model") or "").strip(), "size_bytes": int(item.get("size") or 0),
                      "partitions": partitions})
    return found


def parse_manual_partitions(text: str) -> list[dict[str, str]]:
    """Parse DEVICE MOUNTPOINT SIZE FILESYSTEM FLAGS rows."""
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
        if not (device.startswith("/dev/") or device == "new") or device in devices:
            raise ValueError(f"Line {number}: invalid or duplicate device")
        if (mount != "none" and (not mount.startswith("/") or ".." in mount.split("/"))) or (mount in mounts and mount != "none"):
            raise ValueError(f"Line {number}: invalid or duplicate mountpoint")
        if size.lower() != "existing" and size.lower() != "rest" and not size.lower().endswith(("gib", "mib")):
            raise ValueError(f"Line {number}: size must be GiB, MiB, rest, or existing")
        if fs not in {"ext4", "btrfs", "xfs", "vfat", "swap", "ntfs", "exfat", "unknown"}:
            raise ValueError(f"Line {number}: unsupported filesystem")
        if not set(flags).issubset({"esp", "boot", "format", "noformat"}):
            raise ValueError(f"Line {number}: flags may be esp, boot, format, noformat")
        devices.add(device)
        if mount != "none": mounts.add(mount)
        result.append({"device": device, "mountpoint": mount, "size": size,
                       "filesystem": fs, "flags": flags})
    if not result or not any(p["mountpoint"] == "/" for p in result):
        raise ValueError("Partition layout must include a root (/) mountpoint.")
    if sum(p["size"].lower() == "rest" for p in result) > 1:
        raise ValueError("Only one partition may consume the remaining space.")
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
    #packages, #manual-partitions, #preview { height: 1fr; min-height: 7; }
    #preview { border: round $primary; padding: 1; overflow: auto; }
    .actions { height: auto; padding: 1 2; background: $panel; }
    .hint { color: $text-muted; margin-bottom: 1; }
    """
    BINDINGS = [("ctrl+g", "generate", "Generate files"), ("ctrl+q", "quit", "Quit")]

    def __init__(self):
        super().__init__()
        self.disks: list[dict[str, Any]] = []
        self.accounts: list[dict[str, Any]] = []
        self.account_secrets: dict[str, str] = {}
        self.root_secret = ""
        self.luks_secret = ""
        self.installer_language = "en"
        self.locale_applied = False
        self.system_locale = "en_US.UTF-8"

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="language"):
            with TabPane("Language", id="language"):
                with VerticalScroll(classes="page"):
                    yield Label("Installer language", classes="field-label")
                    yield Select([("English", "en"), ("Русский", "ru")], value="en", allow_blank=False, id="installer-language")
                    yield Static("Changes the TUI language only. The installed system locale follows this selection until you explicitly Apply a locale.", classes="hint")
            with TabPane("Locales", id="locales"):
                with VerticalScroll(classes="page"):
                    yield Label("System locale", classes="field-label")
                    yield Select([("English (United States)", "en_US.UTF-8"), ("English (United Kingdom)", "en_GB.UTF-8"),
                                  ("Russian (Russia)", "ru_RU.UTF-8")], value="en_US.UTF-8", allow_blank=False, id="system-locale")
                    yield Button("Apply locale", id="apply-locale")
                    yield Static("Until Apply is pressed, this value tracks the installer language automatically.", classes="hint")
            with TabPane("Disk configuration", id="disk-configuration"):
                with VerticalScroll(classes="page"):
                    yield Label("Target disk / root source", classes="field-label")
                    yield Select([], prompt="Select disk or root mountpoint", allow_blank=True, id="disk")
                    yield Button("Rescan disks", id="rescan")
                    yield Label("Root mountpoint path (Use root mountpoint)", classes="field-label")
                    yield Input(value="/mnt/sysroot", id="mount-root")
                    yield Label("Partitioning mode", classes="field-label")
                    yield Select([("Guided (create a new layout)", "guided"), ("Manual (edit partition table)", "manual"),
                                  ("Use root mountpoint", "mountpoint")], value="guided", allow_blank=False, id="partition-mode")
                    yield Label("Partition table", classes="field-label")
                    yield Select([("GPT", "gpt"), ("MBR / DOS", "mbr")], value="gpt", allow_blank=False, id="partition-table")
                    yield Label("Guided layout", classes="field-label")
                    yield Select([("EFI + root", "efi-root"), ("EFI + root + home", "efi-root-home"),
                                  ("EFI + swap + root", "efi-swap-root")], value="efi-root", allow_blank=False, id="layout")
                    yield Label("Root filesystem", classes="field-label")
                    yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs")], value="btrfs", allow_blank=False, id="filesystem")
                    yield Label("Btrfs compression / snapshots", classes="field-label")
                    yield Select([("zstd", "zstd"), ("lzo", "lzo"), ("None", "none")], value="zstd", allow_blank=False, id="compression")
                    yield Select([("No snapshots", "none"), ("Snapper preference", "snapper")], value="none", allow_blank=False, id="snapshots")
                    yield Label("Disk encryption", classes="field-label")
                    yield Select([("Disabled", "none"), ("LUKS2", "luks2")], value="none", allow_blank=False, id="encryption")
                    yield Label("LUKS2 passphrase", classes="field-label"); yield Input(password=True, id="luks-password")
                    yield Label("Confirm LUKS2 passphrase", classes="field-label"); yield Input(password=True, id="luks-password-confirm")
                    yield Label("LVM", classes="field-label")
                    yield Select([("Disabled", "none"), ("LVM inside encryption", "lvm")], value="none", allow_blank=False, id="lvm")
                    yield Label("Partition editor", classes="field-label")
                    yield Select([], prompt="Select a partition to edit", allow_blank=True, id="partition-select")
                    yield Input(placeholder="Device path (or 'new')", id="partition-device")
                    yield Input(placeholder="Mountpoint: /, /home, /boot/efi, or none", id="partition-mount")
                    yield Input(placeholder="Size: 1GiB, 40GiB, rest, existing", id="partition-size")
                    yield Select([("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs"), ("FAT32 / ESP", "vfat"), ("Swap", "swap"), ("NTFS", "ntfs"), ("exFAT", "exfat"), ("Unknown / preserve", "unknown")], value="btrfs", allow_blank=False, id="partition-fs")
                    yield Input(placeholder="Flags: esp,boot,format (optional)", id="partition-flags")
                    with Horizontal():
                        yield Button("Add partition", id="add-partition")
                        yield Button("Update selected", id="update-partition")
                        yield Button("Remove selected", id="remove-partition")
                    yield TextArea("# DEVICE MOUNTPOINT SIZE FILESYSTEM [FLAGS]\n# /dev/nvme0n1p1 /boot/efi 1GiB vfat esp,format\n# /dev/nvme0n1p2 / rest btrfs format\n", id="manual-partitions")
                    yield Static("Existing partitions are discovered read-only. This editor records intended changes only; it does not repartition, format, or mount anything.", classes="hint")
            with TabPane("Swap", id="swap"):
                with VerticalScroll(classes="page"):
                    yield Label("Swap configuration", classes="field-label")
                    yield Select([("Disabled", "none"), ("Swap partition", "partition"), ("Swap file", "file")], value="none", allow_blank=False, id="swap-type")
                    yield Input(value="8GiB", placeholder="Swap file size", id="swap-size")
            with TabPane("Bootloader", id="bootloader-tab"):
                with VerticalScroll(classes="page"):
                    yield Label("Firmware mode", classes="field-label")
                    yield Select([("UEFI", "uefi"), ("Legacy BIOS", "bios")], value="uefi", allow_blank=False, id="boot-mode")
                    yield Label("Bootloader", classes="field-label")
                    yield Select([("GRUB", "grub"), ("systemd-boot", "systemd-boot")], value="grub", allow_blank=False, id="bootloader")
                    yield Label("Secure Boot preference", classes="field-label")
                    yield Select([("Automatic", "auto"), ("Enabled", "enabled"), ("Disabled", "disabled")], value="auto", allow_blank=False, id="secure-boot")
            with TabPane("Hostname", id="hostname-tab"):
                with VerticalScroll(classes="page"):
                    yield Label("Hostname", classes="field-label"); yield Input(value="fedora", id="hostname")
            with TabPane("Authentication", id="authentication"):
                with VerticalScroll(classes="page"):
                    yield Label("Accounts", classes="field-label")
                    yield Select([], prompt="Select account", allow_blank=True, id="account-select")
                    yield Input(placeholder="Username", id="username")
                    yield Input(placeholder="Full name (optional)", id="full-name")
                    yield Input(value="wheel", placeholder="Groups, comma-separated", id="groups")
                    yield Input(password=True, placeholder="Account password (blank = prompt at install)", id="user-password")
                    yield Input(password=True, placeholder="Confirm account password", id="user-password-confirm")
                    with Horizontal():
                        yield Button("Add account", id="add-account")
                        yield Button("Update account", id="update-account")
                        yield Button("Remove account", id="remove-account")
                    yield Label("Root account", classes="field-label")
                    yield Select([("Locked (recommended)", "locked"), ("Enable root", "enabled")], value="locked", allow_blank=False, id="root-account")
                    yield Input(password=True, placeholder="Root password", id="root-password")
                    yield Input(password=True, placeholder="Confirm root password", id="root-password-confirm")
            with TabPane("Network configuration", id="network"):
                with VerticalScroll(classes="page"):
                    yield Select([("DHCP / automatic", "dhcp"), ("Manual configuration (planned)", "manual")], value="dhcp", allow_blank=False, id="network-mode")
                    yield Static("Network settings are saved as declarative configuration. No network changes are made by this TUI.", classes="hint")
            with TabPane("Packages", id="packages-tab"):
                with VerticalScroll(classes="page"):
                    yield Label("Package manager", classes="field-label")
                    yield Static("DNF (enabled by default)")
                    yield Label("Network utilities", classes="field-label")
                    yield Select([("Enabled", "enabled"), ("Disabled", "disabled")], value="enabled", allow_blank=False, id="network-utils")
                    yield Label("Audio", classes="field-label")
                    yield Select([("PipeWire", "pipewire"), ("PulseAudio", "pulseaudio"), ("None", "none")], value="pipewire", allow_blank=False, id="audio")
                    yield Label("CUPS printing", classes="field-label")
                    yield Select([("Disabled", "disabled"), ("Enabled", "enabled")], value="disabled", allow_blank=False, id="cups")
                    yield Label("Filesystem utilities", classes="field-label")
                    yield Select([("Enabled", "enabled"), ("Disabled", "disabled")], value="enabled", allow_blank=False, id="fs-utils")
                    yield Label("parted", classes="field-label")
                    yield Select([("Enabled", "enabled"), ("Disabled", "disabled")], value="enabled", allow_blank=False, id="parted")
                    yield Label("Disk utilities (one package per line)", classes="field-label")
                    yield TextArea("btrfs-progs\\ne2fsprogs\\nxfsprogs\\ndosfstools\\ngdisk\\nparted\\n", id="disk-utils")
                    yield Label("Additional packages (one per line)", classes="field-label")
                    yield TextArea("vim\ngit\ncurl\n", show_line_numbers=True, id="packages")
            with TabPane("Time", id="time"):
                with VerticalScroll(classes="page"):
                    yield Label("Timezone", classes="field-label"); yield Input(value="UTC", id="timezone")
                    yield Label("Automatic time synchronization (NTP)", classes="field-label")
                    yield Select([("Enabled", True), ("Disabled", False)], value=True, allow_blank=False, id="ntp")
            with TabPane("Review / YAML", id="review"):
                with Vertical(classes="page"):
                    yield Static("Secrets are kept outside the YAML file and encrypted in a separate credentials vault.", classes="hint")
                    yield Static("", id="preview")
                    yield Label("Credentials vault passphrase", classes="field-label")
                    yield Input(password=True, id="creds-passphrase")
                    yield Input(password=True, placeholder="Confirm vault passphrase", id="creds-passphrase-confirm")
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
            options = [(f'{d["device"]} — {d["model"] or "Unknown"} — {d["size_bytes"] / 1024**3:.1f} GiB', d["device"]) for d in self.disks]
            options.append(("Use root mountpoint…", USE_MOUNT))
            selector.set_options(options)
            self.query_one("#partition-select", Select).set_options([
                (f'{p["device"]} — {p["filesystem"] or "unknown"} — {p["size_bytes"] / 1024**3:.1f} GiB', p["device"])
                for d in self.disks for p in d["partitions"]])
            self.notify(f"Found {len(self.disks)} disk(s)", title="Read-only disk scan")
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            self.disks = []; selector.set_options([("Use root mountpoint…", USE_MOUNT)])
            self.notify(f"Disk scan failed: {exc}", title="Warning", severity="warning")

    def on_button_pressed(self, event: Button.Pressed):
        actions = {
            "rescan": self.rescan_disks, "refresh": self.refresh_preview,
            "generate": self.action_generate, "quit": self.exit,
            "apply-locale": self.apply_locale, "add-partition": self.add_partition,
            "update-partition": self.update_partition, "remove-partition": self.remove_partition,
            "add-account": self.add_account, "update-account": self.update_account,
            "remove-account": self.remove_account,
        }
        action = actions.get(event.button.id)
        if action: action()
        self.refresh_preview()

    def on_input_changed(self, event: Input.Changed): self.refresh_preview()
    def on_text_area_changed(self, event: TextArea.Changed): self.refresh_preview()
    def on_select_changed(self, event: Select.Changed):
        if event.select.id == "installer-language" and not self.locale_applied:
            self.sync_locale()
        elif event.select.id == "disk":
            self.load_existing_disk_partitions()
        elif event.select.id == "partition-select":
            self.load_partition()
        elif event.select.id == "account-select":
            self.load_account()
        self.refresh_preview()

    def load_existing_disk_partitions(self):
        selected = value(self.query_one("#disk", Select), "")
        disk = next((d for d in self.disks if d["device"] == selected), None)
        if not disk:
            return
        rows = []
        for part in disk["partitions"]:
            mounts = [m for m in part.get("mountpoints", []) if m]
            mount = mounts[0] if mounts else "none"
            fs = part.get("filesystem") or "unknown"
            if fs not in {"ext4", "btrfs", "xfs", "vfat", "swap", "ntfs", "exfat"}:
                fs = "unknown"
            rows.append(f'{part["device"]} {mount} existing {fs} noformat')
        self.set_partition_rows(rows)
        self.notify(f"Loaded {len(rows)} existing partition(s) for editing.", title="Read-only partition scan")

    def sync_locale(self):
        lang = value(self.query_one("#installer-language", Select), "en")
        self.system_locale = "ru_RU.UTF-8" if lang == "ru" else "en_US.UTF-8"
        self.query_one("#system-locale", Select).value = self.system_locale

    def apply_locale(self):
        self.system_locale = value(self.query_one("#system-locale", Select), "en_US.UTF-8")
        self.locale_applied = True
        self.notify("System locale applied; it will no longer follow installer language.")

    def partition_rows(self) -> list[str]:
        editor = self.query_one("#manual-partitions", TextArea)
        return [line for line in editor.text.splitlines() if line.strip() and not line.lstrip().startswith("#")]

    def partition_form_row(self) -> str:
        device = self.query_one("#partition-device", Input).value.strip() or "new"
        mount = self.query_one("#partition-mount", Input).value.strip()
        size = self.query_one("#partition-size", Input).value.strip()
        fs = value(self.query_one("#partition-fs", Select), "btrfs")
        flags = self.query_one("#partition-flags", Input).value.strip()
        if not mount or not size: raise ValueError("Enter mountpoint and size.")
        return " ".join([device, mount, size, fs] + ([flags] if flags else []))

    def set_partition_rows(self, rows):
        self.query_one("#manual-partitions", TextArea).text = "# DEVICE MOUNTPOINT SIZE FILESYSTEM [FLAGS]\n" + "\n".join(rows) + ("\n" if rows else "")
        self.query_one("#partition-select", Select).set_options([(row.split()[0] + " → " + row.split()[1], str(i)) for i, row in enumerate(rows)])

    def add_partition(self):
        row = self.partition_form_row()
        rows = self.partition_rows() + [row]
        self.set_partition_rows(rows)
        self.notify("Partition added to the plan.")

    def load_partition(self):
        selected = value(self.query_one("#partition-select", Select), "")
        try: row = self.partition_rows()[int(selected)]
        except (ValueError, IndexError): return
        parts = row.split()
        self.query_one("#partition-device", Input).value = parts[0]
        self.query_one("#partition-mount", Input).value = parts[1]
        self.query_one("#partition-size", Input).value = parts[2]
        self.query_one("#partition-fs", Select).value = parts[3]
        self.query_one("#partition-flags", Input).value = parts[4] if len(parts) > 4 else ""

    def update_partition(self):
        selected = value(self.query_one("#partition-select", Select), "")
        if selected == "": raise ValueError("Select a partition to update.")
        rows = self.partition_rows(); rows[int(selected)] = self.partition_form_row(); self.set_partition_rows(rows)

    def remove_partition(self):
        selected = value(self.query_one("#partition-select", Select), "")
        if selected == "": raise ValueError("Select a partition to remove.")
        rows = self.partition_rows(); rows.pop(int(selected)); self.set_partition_rows(rows)

    def load_account(self):
        selected = value(self.query_one("#account-select", Select), "")
        try: account = self.accounts[int(selected)]
        except (ValueError, IndexError): return
        self.query_one("#username", Input).value = account["username"]
        self.query_one("#full-name", Input).value = account.get("full_name") or ""
        self.query_one("#groups", Input).value = ",".join(account.get("groups", []))
        self.query_one("#user-password", Input).value = self.account_secrets.get(account["username"], "")
        self.query_one("#user-password-confirm", Input).value = self.account_secrets.get(account["username"], "")

    def account_from_form(self):
        username = self.query_one("#username", Input).value.strip()
        if not username or not username.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Enter a valid username.")
        groups = [g.strip() for g in self.query_one("#groups", Input).value.split(",") if g.strip()]
        password = self.query_one("#user-password", Input).value
        confirm = self.query_one("#user-password-confirm", Input).value
        if password != confirm: raise ValueError("Account password confirmation does not match.")
        return {"username": username, "full_name": self.query_one("#full-name", Input).value.strip() or None,
                "groups": groups, "password": {"source": "credentials", "key": "account:" + username} if password else {"source": "prompt"}}, password

    def refresh_account_select(self):
        self.query_one("#account-select", Select).set_options([(a["username"], str(i)) for i, a in enumerate(self.accounts)])

    def add_account(self):
        account, password = self.account_from_form()
        if any(a["username"] == account["username"] for a in self.accounts): raise ValueError("Username already exists; use Update account.")
        self.accounts.append(account)
        if password: self.account_secrets[account["username"]] = password
        self.refresh_account_select()
        self.notify("Account added.")

    def update_account(self):
        selected = value(self.query_one("#account-select", Select), "")
        if selected == "": raise ValueError("Select an account to update.")
        account, password = self.account_from_form()
        old_name = self.accounts[int(selected)]["username"]
        self.accounts[int(selected)] = account
        self.account_secrets.pop(old_name, None)
        if password: self.account_secrets[account["username"]] = password
        self.refresh_account_select()

    def remove_account(self):
        selected = value(self.query_one("#account-select", Select), "")
        if selected == "": raise ValueError("Select an account to remove.")
        account = self.accounts.pop(int(selected))
        self.account_secrets.pop(account["username"], None)
        self.refresh_account_select()

    def collect_config(self) -> dict[str, Any]:
        disk_path = value(self.query_one("#disk", Select), "")
        if disk_path == USE_MOUNT:
            mode, disk_path = "mountpoint", ""
        else:
            mode = value(self.query_one("#partition-mode", Select), "guided")
        selected = next((d for d in self.disks if d["device"] == disk_path), None)
        manual = parse_manual_partitions("\n".join(self.partition_rows())) if mode == "manual" else []
        enc = value(self.query_one("#encryption", Select), "none") == "luks2"
        packages = [x.strip() for x in self.query_one("#packages", TextArea).text.splitlines() if x.strip() and not x.strip().startswith("#")]
        lang = value(self.query_one("#installer-language", Select), "en")
        locale = self.system_locale if self.locale_applied else ("ru_RU.UTF-8" if lang == "ru" else "en_US.UTF-8")
        root_enabled = value(self.query_one("#root-account", Select), "locked") == "enabled"
        return build_config(
            installer_language=lang, hostname=self.query_one("#hostname", Input).value,
            timezone=self.query_one("#timezone", Input).value, locale=locale,
            packages=packages, audio=value(self.query_one("#audio", Select), "pipewire"),
            disk={"device": disk_path or None, "identity": selected["identity"] if selected else None,
                  "model": selected["model"] if selected else None, "size_bytes": selected["size_bytes"] if selected else None},
            partitioning={
                "mode": mode, "table": value(self.query_one("#partition-table", Select), "gpt"),
                "layout": value(self.query_one("#layout", Select), "efi-root"),
                "filesystem": value(self.query_one("#filesystem", Select), "btrfs"),
                "compression": value(self.query_one("#compression", Select), "zstd"),
                "snapshots": value(self.query_one("#snapshots", Select), "none"),
                "encryption": {"enabled": enc, "type": "luks2", "password": {"source": "credentials", "key": "luks_password"} if enc else {"source": "disabled"}},
                "lvm": {"enabled": value(self.query_one("#lvm", Select), "none") == "lvm", "inside_encryption": True, "volume_group": "fedora"},
                "partitions": manual, "mount_root": self.query_one("#mount-root", Input).value.strip() if mode == "mountpoint" else None,
            },
            swap={"type": value(self.query_one("#swap-type", Select), "none"), "size": self.query_one("#swap-size", Input).value.strip()},
            boot={"mode": value(self.query_one("#boot-mode", Select), "uefi"),
                  "loader": value(self.query_one("#bootloader", Select), "grub"),
                  "secure_boot": value(self.query_one("#secure-boot", Select), "auto")},
            user={"root": {"enabled": root_enabled, "password": {"source": "credentials", "key": "root_password"} if root_enabled else {"source": "disabled"}},
                  "accounts": self.accounts},
            network={"hostname": self.query_one("#hostname", Input).value.strip(),
                     "mode": value(self.query_one("#network-mode", Select), "dhcp")},
            time_sync=self.query_one("#ntp", Select).value is True,
            package_options={
                "dnf": True, "network_utilities": value(self.query_one("#network-utils", Select), "enabled") == "enabled",
                "cups": value(self.query_one("#cups", Select), "disabled") == "enabled",
                "filesystem_utilities": value(self.query_one("#fs-utils", Select), "enabled") == "enabled",
                "parted": value(self.query_one("#parted", Select), "enabled") == "enabled",
                "disk_utilities": [p.strip() for p in self.query_one("#disk-utils", TextArea).text.splitlines() if p.strip()],
            })

    def refresh_preview(self):
        try: self.query_one("#preview", Static).update(dump_config(self.collect_config()))
        except (ValueError, LookupError, IndexError) as exc: self.query_one("#preview", Static).update(f"Configuration needs attention:\n{exc}")

    def action_generate(self):
        try:
            config = self.collect_config()
            mode = config["storage"]["partitioning"]["mode"]
            if mode != "mountpoint" and not config["storage"]["disk"]["device"]: raise ValueError("Select a target disk.")
            if mode == "mountpoint" and not config["storage"]["partitioning"]["mount_root"]: raise ValueError("Enter the root mountpoint.")
            if not self.accounts: raise ValueError("Add at least one user account.")
            secrets = {"account:" + username: password for username, password in self.account_secrets.items()}
            root_enabled = config["users"]["root"]["enabled"]
            root_pw = self.query_one("#root-password", Input).value
            root_confirm = self.query_one("#root-password-confirm", Input).value
            if root_pw != root_confirm: raise ValueError("Root password confirmation does not match.")
            if root_enabled:
                if not root_pw: raise ValueError("Enter a root password or lock the root account.")
                secrets["root_password"] = root_pw
            luks_enabled = config["storage"]["partitioning"]["encryption"]["enabled"]
            luks_pw = self.query_one("#luks-password", Input).value
            luks_confirm = self.query_one("#luks-password-confirm", Input).value
            if luks_pw != luks_confirm: raise ValueError("LUKS2 password confirmation does not match.")
            if luks_enabled:
                if not luks_pw: raise ValueError("Enter the LUKS2 passphrase.")
                secrets["luks_password"] = luks_pw
            if secrets:
                vault_pw = self.query_one("#creds-passphrase", Input).value
                vault_confirm = self.query_one("#creds-passphrase-confirm", Input).value
                if not vault_pw or vault_pw != vault_confirm: raise ValueError("Set and confirm the credentials-vault passphrase.")
                write_credentials(secrets, Path.cwd() / "dnfstrap.credentials.enc", vault_pw)
            write_config(config, Path.cwd() / "dnfstrap.yaml")
            self.notify("Configuration files generated.", title="Saved")
        except (ValueError, OSError, ImportError, IndexError) as exc:
            self.notify(str(exc), title="Cannot generate configuration", severity="error")


def main():
    DnfstrapApp().run()


if __name__ == "__main__":
    main()
