"""In-memory storage layout editor UI.

This module is intentionally UI-only: it does not probe or modify block devices.
"""
from __future__ import annotations

import json
import subprocess
from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static


def scan_physical_disks() -> list[tuple[str, str]]:
    """Read physical disk metadata using lsblk; never open devices for writing."""
    command = [
        "lsblk", "--json", "--bytes", "--paths", "--nodeps",
        "--output", "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,RO",
    ]
    completed = subprocess.run(command, check=True, capture_output=True, text=True, timeout=8)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("lsblk returned invalid JSON") from error

    disks: list[tuple[str, str]] = []
    for device in payload.get("blockdevices", []):
        name = str(device.get("name") or "").rsplit("/", 1)[-1]
        if device.get("type") != "disk" or not device.get("path"):
            continue
        if name.startswith(("zram", "loop", "ram")):
            continue
        path = str(device["path"])
        model = " ".join(str(device.get("model") or "").split()) or "Unknown model"
        size = float(device.get("size") or 0)
        units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
        unit_index = 0
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        transport = str(device.get("tran") or "").upper()
        label = f"{path} · {model} · {size:.1f} {units[unit_index]}"
        if transport:
            label += f" · {transport}"
        if device.get("rm"):
            label += " · removable"
        if device.get("ro"):
            label += " · read-only"
        disks.append((label, path))
    return disks



def _format_size(value: Any) -> str:
    size = float(value or 0)
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
    unit_index = 0
    while size >= 1024 and unit_index < len(units) - 1:
        size /= 1024
        unit_index += 1
    return f"{size:.1f} {units[unit_index]}"


def scan_disk_layout(disk: str) -> list[dict[str, str]]:
    """Read a disk and its descendants with lsblk; never modify block devices."""
    if not disk or not disk.startswith("/dev/"):
        raise ValueError("Select a valid target disk before opening the storage editor.")
    command = [
        "lsblk", "--json", "--bytes", "--paths", "--tree",
        "--output",
        "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,RO,FSTYPE,FSVER,LABEL,UUID,"
        "MOUNTPOINTS,PARTLABEL,PARTUUID,PARTTYPE,PARTFLAGS,PKNAME",
        disk,
    ]
    completed = subprocess.run(command, check=True, capture_output=True, text=True, timeout=8)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("lsblk returned invalid JSON") from error

    devices: list[dict[str, str]] = []

    def visit(node: dict[str, Any], parent: str = "") -> None:
        path = str(node.get("path") or "")
        kind = str(node.get("type") or "unknown")
        if path and kind != "disk":
            entry = {
                "kind": "partition" if kind == "part" else kind,
                "device": path,
                "parent": parent,
                "name": str(node.get("partlabel") or node.get("label") or path),
                "size": _format_size(node.get("size")),
                "filesystem": str(node.get("fstype") or ""),
                "fs_version": str(node.get("fsver") or ""),
                "label": str(node.get("label") or ""),
                "uuid": str(node.get("uuid") or ""),
                "mountpoint": ", ".join(str(point) for point in (node.get("mountpoints") or []) if point),
                "partition_label": str(node.get("partlabel") or ""),
                "partition_uuid": str(node.get("partuuid") or ""),
                "partition_type": str(node.get("parttype") or ""),
                "flags": str(node.get("partflags") or ""),
                "read_only": "yes" if node.get("ro") else "no",
                "action": "preserve",
            }
            devices.append(entry)
            parent = path
        for child in node.get("children") or []:
            visit(child, parent)

    for root in payload.get("blockdevices") or []:
        visit(root)
    return devices


FILESYSTEMS = [
    ("Btrfs", "btrfs"),
    ("ext4", "ext4"),
    ("XFS", "xfs"),
    ("FAT32", "vfat"),
    ("Swap", "swap"),
]


class StorageExitMixin:
    BINDINGS = [("ctrl+g", "request_exit", "Quit")]

    def action_request_exit(self) -> None:
        self.app.action_request_exit()


class StoragePropertyDialog(StorageExitMixin, ModalScreen[dict[str, str] | None]):
    CSS = """
    StoragePropertyDialog { align: center middle; }
    #storage-property-card { width: 64; height: auto; border: round $primary; padding: 1 2; background: $surface; }
    #storage-property-actions { height: auto; margin-top: 1; }
    #storage-property-actions Button { width: 1fr; }
    """

    def __init__(self, title: str, field: str, value: str, choices: list[tuple[str, str]] | None = None):
        super().__init__()
        self.dialog_title = title
        self.field = field
        self.value = value
        self.choices = choices

    def compose(self) -> ComposeResult:
        with Vertical(id="storage-property-card"):
            yield Static(self.dialog_title)
            if self.choices:
                current = self.value if self.value in [value for _, value in self.choices] else self.choices[0][1]
                yield Select(self.choices, value=current, allow_blank=False, id="property-value")
            else:
                yield Input(value=self.value, id="property-value")
            with Horizontal(id="storage-property-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        else:
            widget = self.query_one("#property-value")
            value = widget.value if isinstance(widget, Select) else widget.value.strip()
            self.dismiss({self.field: str(value)})


class CreateStorageDialog(StorageExitMixin, ModalScreen[dict[str, str] | None]):
    CSS = """
    CreateStorageDialog { align: center middle; }
    #create-storage-card { width: 72; height: 90%; max-height: 90%; border: round $primary; padding: 1 2; background: $surface; }
    #create-storage-fields { height: 1fr; min-height: 3; }
    #create-storage-actions { height: auto; margin-top: 1; }
    #create-storage-actions Button { width: 1fr; }
    .storage-form-label { margin-top: 1; }
    """

    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind

    def compose(self) -> ComposeResult:
        with Vertical(id="create-storage-card"):
            yield Static(f"Create {self.kind}")
            with VerticalScroll(id="create-storage-fields"):
                if self.kind == "Volume":
                    yield Label("Parent disk / volume group", classes="storage-form-label")
                    yield Input(placeholder="/dev/sda or /dev/fedora", id="parent")
                    yield Label("Device path (new or existing)", classes="storage-form-label")
                    yield Input(placeholder="/dev/sda2 or /dev/fedora/root", id="device")
                    yield Label("Operation", classes="storage-form-label")
                    yield Select([("Create new partition", "create"), ("Keep existing", "preserve"), ("Format existing", "format")], value="create", allow_blank=False, id="action")
                    yield Label("Size", classes="storage-form-label")
                    yield Input(placeholder="100 GiB or remaining", id="size")
                    yield Label("Filesystem", classes="storage-form-label")
                    yield Select(FILESYSTEMS, value="btrfs", allow_blank=False, id="filesystem")
                    yield Label("Mountpoint", classes="storage-form-label")
                    yield Input(placeholder="/, /home, /boot, swap…", id="mountpoint")
                    yield Label("Partition flags (comma-separated)", classes="storage-form-label")
                    yield Input(placeholder="boot, esp", id="flags")
                elif self.kind == "LUKS":
                    yield Label("Backing device", classes="storage-form-label")
                    yield Input(placeholder="/dev/sda2", id="device")
                    yield Label("Mapper name", classes="storage-form-label")
                    yield Input(placeholder="cryptroot", id="name")
                    yield Label("Container type", classes="storage-form-label")
                    yield Select([("LUKS2", "luks2")], value="luks2", allow_blank=False, id="container-type")
                else:
                    yield Label("Physical device / opened mapper", classes="storage-form-label")
                    yield Input(placeholder="/dev/mapper/cryptroot", id="device")
                    yield Label("Volume group name", classes="storage-form-label")
                    yield Input(placeholder="fedora", id="name")
            with Horizontal(id="create-storage-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Create", id="create", variant="primary")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        result: dict[str, str] = {"kind": self.kind.lower()}
        for key in ("parent", "device", "name", "size", "mountpoint", "flags"):
            try:
                result[key] = self.query_one(f"#{key}", Input).value.strip()
            except Exception:
                pass
        for key in ("action", "filesystem", "container-type"):
            try:
                result[key.replace("-", "_")] = str(self.query_one(f"#{key}", Select).value)
            except Exception:
                pass
        self.dismiss(result)


class CreateStorageMenu(StorageExitMixin, ModalScreen[str | None]):
    CSS = """
    CreateStorageMenu { align: center middle; }
    #create-menu-card { width: 42; height: auto; border: round $primary; padding: 1 2; background: $surface; }
    #create-menu-card Button { width: 1fr; margin-top: 1; }
    """

    def compose(self) -> ComposeResult:
        with Vertical(id="create-menu-card"):
            yield Static("Create storage object")
            yield Button("Volume", id="volume")
            yield Button("LUKS", id="luks")
            yield Button("LVM", id="lvm")
            yield Button("Cancel", id="cancel")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        kinds = {"volume": "Volume", "luks": "LUKS", "lvm": "LVM"}
        self.dismiss(kinds.get(event.button.id))


class StorageEditorScreen(StorageExitMixin, ModalScreen[list[dict[str, str]]]):
    """Edit a storage layout draft without touching real devices."""

    CSS = """
    StorageEditorScreen #storage-shell { height: 1fr; padding: 1 3; }
    #storage-tree { height: 1fr; min-height: 5; border: round $primary; padding: 1 2; }
    #storage-selection { margin-top: 1; }
    #storage-actions { height: auto; margin-top: 1; }
    #storage-actions Button { min-width: 12; }
    #storage-footer { height: auto; margin-top: 1; }
    #storage-footer Button { min-width: 16; }
    #storage-refresh { width: auto; min-width: 12; }
    .storage-muted { color: $text-muted; }
    """

    def __init__(self, layout: list[dict[str, str]] | None, disk: str):
        super().__init__()
        self.storage_layout = [dict(item) for item in (layout or [])]
        self.disk = disk or "(no target disk selected)"
        self.has_local_edits = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Vertical(id="storage-shell"):
            yield Static("Partition Disk", id="page-heading")
            yield Static(f"Target: {self.disk}", classes="storage-muted")
            yield Static(
                "Existing disk metadata is read-only. Changes remain in this session's draft; no disk operations are performed.",
                classes="storage-muted",
            )
            yield Static("", id="storage-tree")
            yield Select([], allow_blank=True, prompt="Select a storage object", id="storage-selection")
            with Horizontal(id="storage-actions"):
                yield Button("Create", id="create", variant="primary")
                yield Button("Delete", id="delete")
                yield Button("Rename", id="rename")
                yield Button("Format", id="format")
                yield Button("Resize", id="resize")
                yield Button("Mountpoint", id="mountpoint")
            with Horizontal(id="storage-footer"):
                yield Button("Refresh inventory", id="storage-refresh")
                yield Button("Cancel", id="cancel")
                yield Button("Done", id="done", variant="primary")
        yield Footer()

    def on_mount(self) -> None:
        if not self.storage_layout and self.disk.startswith("/dev/"):
            self.refresh_inventory()
        else:
            self.refresh_layout()

    def refresh_inventory(self) -> None:
        if self.has_local_edits:
            self.notify("Refresh is unavailable after editing this draft; reopen the editor to reload disk data.", severity="warning")
            return
        try:
            self.storage_layout = scan_disk_layout(self.disk)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            self.notify(f"Unable to read disk layout: {error}", severity="error", timeout=8)
        self.refresh_layout()

    def refresh_layout(self) -> None:
        lines = [f"Disk  {self.disk}"]
        choices: list[tuple[str, str]] = []
        if not self.storage_layout:
            lines.extend(["└── No partitions or storage devices found.", "", "Use Create to add a draft Volume, LUKS container or LVM group."])
        else:
            depths: list[int] = []
            for index, item in enumerate(self.storage_layout):
                parent = item.get("parent") or item.get("device", "")
                parent_index = None
                for candidate_index, candidate in enumerate(self.storage_layout[:index]):
                    candidate_name = candidate.get("name", "")
                    candidate_device = candidate.get("device", "")
                    if parent and parent in (candidate_name, candidate_device, f"/dev/mapper/{candidate_name}"):
                        parent_index = candidate_index
                depth = depths[parent_index] + 1 if parent_index is not None else 1
                depths.append(depth)
                kind = item.get("kind", "volume")
                label = item.get("name") or item.get("device") or f"{kind} {index + 1}"
                details = [
                    item.get("device", ""), item.get("size", ""), item.get("filesystem", ""),
                    item.get("label", ""), item.get("mountpoint", ""),
                    f"flags: {item['flags']}" if item.get("flags") else "",
                    f"UUID: {item['uuid']}" if item.get("uuid") else "",
                ]
                suffix = " · ".join(part for part in details if part and part != label)
                prefix = "    " * (depth - 1) + ("└── " if index == len(self.storage_layout) - 1 else "├── ")
                lines.append(f"{prefix}{label}  [{kind.upper()}]" + (f"  {suffix}" if suffix else ""))

                device = item.get("device") or label
                size = item.get("size") or "—"
                filesystem = item.get("filesystem") or "—"
                mountpoint = item.get("mountpoint") or "—"
                display_kind = {
                    "partition": "Volume",
                    "part": "Volume",
                    "crypt": "LUKS",
                    "luks": "LUKS",
                    "lvm": "LVM",
                    "vg": "LVM",
                    "lv": "LVM",
                }.get(kind.lower(), kind.upper())
                choices.append((
                    f"{device} - {size} - {filesystem} - {mountpoint} - {display_kind}",
                    str(index),
                ))
        self.query_one("#storage-tree", Static).update("\n".join(lines))
        selector = self.query_one("#storage-selection", Select)
        selector.set_options(choices)
        if choices:
            selector.value = choices[0][1]

    def selected_item(self) -> tuple[int, dict[str, str]] | None:
        value = self.query_one("#storage-selection", Select).value
        if value is Select.BLANK or value is None:
            return None
        index = int(str(value))
        if 0 <= index < len(self.storage_layout):
            return index, self.storage_layout[index]
        return None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        action = event.button.id
        if action == "storage-refresh":
            self.refresh_inventory()
        elif action in ("cancel", "done"):
            self.dismiss(None if action == "cancel" else self.storage_layout)
        elif action == "create":
            self.app.push_screen(CreateStorageMenu(), callback=self.create_menu_result)
        elif action == "delete":
            selected = self.selected_item()
            if selected:
                self.storage_layout.pop(selected[0])
                self.has_local_edits = True
                self.refresh_layout()
                self.notify("Removed from the draft. No disk was changed.")
        elif action in ("rename", "format", "resize", "mountpoint"):
            selected = self.selected_item()
            if not selected:
                self.notify("Select a storage object first.", severity="warning")
                return
            index, item = selected
            field = {"rename": "name", "format": "filesystem", "resize": "size", "mountpoint": "mountpoint"}[action]
            title = {"rename": "Rename storage object", "format": "Select filesystem", "resize": "Set size", "mountpoint": "Assign mountpoint"}[action]
            choices = FILESYSTEMS if action == "format" else None
            current = item.get(field, "")
            if action == "format":
                self.app.push_screen(StoragePropertyDialog(title, field, current, choices), callback=lambda result: self.property_result(index, result))
            else:
                self.app.push_screen(StoragePropertyDialog(title, field, current), callback=lambda result: self.property_result(index, result))

    def create_menu_result(self, kind: str | None) -> None:
        if kind:
            self.app.push_screen(CreateStorageDialog(kind), callback=self.create_result)

    def create_result(self, result: dict[str, str] | None) -> None:
        if result:
            self.storage_layout.append(result)
            self.has_local_edits = True
            self.refresh_layout()
            self.notify(f"{result['kind'].upper()} added to the draft. No disk was changed.")

    def property_result(self, index: int, result: dict[str, str] | None) -> None:
        if result and index < len(self.storage_layout):
            self.storage_layout[index].update(result)
            self.has_local_edits = True
            self.refresh_layout()
