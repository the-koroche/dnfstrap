"""In-memory storage layout editor UI.

This module is intentionally UI-only: it does not probe or modify block devices.
"""
from __future__ import annotations

import json
import subprocess

from .commands import run_command
from .formatting import format_bytes
from .storage_sizes import SizeExpressionError, parse_size_expression
from typing import Any

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, Label, Select, Static, Tree


def scan_physical_disks() -> list[tuple[str, str]]:
    """Read physical disk metadata using lsblk; never open devices for writing."""
    command = [
        "lsblk", "--json", "--bytes", "--paths", "--nodeps",
        "--output", "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,RO",
    ]
    completed = run_command(command, check=True, capture_output=True, text=True, timeout=8)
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


def scan_disk_layout(disk: str) -> list[dict[str, Any]]:
    """Read a disk and its descendants with lsblk; never modify block devices."""
    if not disk or not disk.startswith("/dev/"):
        raise ValueError("Select a valid target disk before opening the storage editor.")
    command = [
        "lsblk", "--json", "--bytes", "--paths", "--tree",
        "--output",
        "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,RO,FSTYPE,FSVER,LABEL,UUID,"
        "MOUNTPOINTS,PARTLABEL,PARTUUID,PARTTYPE,PARTFLAGS,PKNAME,LOG-SEC",
        disk,
    ]
    completed = run_command(command, check=True, capture_output=True, text=True, timeout=8)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("lsblk returned invalid JSON") from error

    devices: list[dict[str, Any]] = []

    def visit(node: dict[str, Any], parent: str = "") -> None:
        path = str(node.get("path") or "")
        kind = str(node.get("type") or "unknown").lower()
        filesystem = str(node.get("fstype") or "")
        if filesystem.lower() == "crypto_luks":
            storage_kind = "luks"
        elif kind == "crypt":
            storage_kind = "volume"
        elif kind == "disk":
            storage_kind = "disk"
        elif kind == "part":
            storage_kind = "partition"
        else:
            storage_kind = kind
        if path:
            entry = {
                "kind": storage_kind,
                "block_type": kind,
                "device": path,
                "parent": parent,
                "name": str(node.get("partlabel") or node.get("label") or path),
                "size": _format_size(node.get("size")),
                "size_bytes": int(node.get("size") or 0),
                "sector_size": int(node.get("log-sec") or 512),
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
    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True)]

    def action_request_exit(self) -> None:
        self.app.action_request_exit()


class StoragePropertyDialog(StorageExitMixin, ModalScreen[dict[str, Any] | None]):
    CSS = """
    StoragePropertyDialog { align: center middle; }
    #storage-property-card { width: 64; height: auto; border: round $primary; padding: 1 2; background: $surface; }
    #storage-property-actions { height: auto; margin-top: 1; }
    #storage-property-actions Button { width: 1fr; }
    .storage-error { color: $error; }
    Input.invalid { border: tall $error; }
    """

    def __init__(self, title: str, field: str, value: str, choices: list[tuple[str, str]] | None = None, size_limit_bytes: int | None = None, sector_size: int = 512):
        super().__init__()
        self.dialog_title = title
        self.field = field
        self.value = value
        self.choices = choices
        self.size_limit_bytes = size_limit_bytes
        self.sector_size = sector_size

    def compose(self) -> ComposeResult:
        with Vertical(id="storage-property-card"):
            yield Static(self.dialog_title)
            if self.choices:
                current = self.value if self.value in [value for _, value in self.choices] else self.choices[0][1]
                yield Select(self.choices, value=current, allow_blank=False, id="property-value")
            else:
                initial = f"{self.value}B" if self.field == "size" and self.value.isdigit() else self.value
                yield Input(value=initial, placeholder="100GiB or remaining-60GiB" if self.field == "size" else "", id="property-value")
                if self.field == "size":
                    yield Static("", id="property-size-error", classes="storage-error")
            with Horizontal(id="storage-property-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Save", id="save", variant="primary")
        yield Footer()

    def on_mount(self) -> None:
        if self.field == "size":
            self.validate_size()

    def on_input_changed(self, event: Input.Changed) -> None:
        if self.field == "size" and event.input.id == "property-value":
            self.validate_size()

    def validate_size(self) -> Any:
        widget = self.query_one("#property-value", Input)
        error = self.query_one("#property-size-error", Static)
        try:
            if self.size_limit_bytes is None or self.size_limit_bytes <= 0:
                raise SizeExpressionError("Unable to determine the available size limit.")
            parse_size_expression(widget.value, self.size_limit_bytes, sector_size=self.sector_size)
        except SizeExpressionError as exc:
            widget.add_class("invalid")
            error.update(str(exc))
            return None
        widget.remove_class("invalid")
        error.update("")
        return True

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        widget = self.query_one("#property-value")
        if self.field == "size":
            if not self.validate_size():
                return
            parsed = parse_size_expression(widget.value, self.size_limit_bytes or 0, sector_size=self.sector_size)
            self.dismiss({"size_input": parsed.expression, "size_bytes": parsed.size_bytes, "size": format_bytes(parsed.size_bytes)})
            return
        value = widget.value if isinstance(widget, Select) else widget.value.strip()
        self.dismiss({self.field: str(value)})


class CreateStorageDialog(StorageExitMixin, ModalScreen[dict[str, Any] | None]):
    CSS = """
    CreateStorageDialog { align: center middle; }
    #create-storage-card { width: 72; height: 90%; max-height: 90%; border: round $primary; padding: 1 2; background: $surface; }
    #create-storage-fields { height: 1fr; min-height: 3; }
    #create-storage-actions { height: auto; margin-top: 1; }
    #create-storage-actions Button { width: 1fr; }
    .storage-form-label { margin-top: 1; }
    .storage-error { color: $error; }
    Input.invalid { border: tall $error; }
    """

    def __init__(self, kind: str, size_limit_bytes: int | None = None, existing_limit_bytes: int | None = None, sector_size: int = 512):
        super().__init__()
        self.kind = kind
        self.size_limit_bytes = size_limit_bytes
        self.existing_limit_bytes = existing_limit_bytes
        self.sector_size = sector_size

    def compose(self) -> ComposeResult:
        with Vertical(id="create-storage-card"):
            yield Static(f"Create {self.kind}")
            with VerticalScroll(id="create-storage-fields"):
                if self.kind == "Volume":
                    yield Label("Operation", classes="storage-form-label")
                    yield Select([("Create new partition", "create"), ("Keep existing", "preserve"), ("Format existing", "format")], value="create", allow_blank=False, id="action")
                    yield Label("Size", classes="storage-form-label")
                    yield Input(placeholder="100GiB, remaining, remaining-60GiB", id="size")
                    yield Static("", id="size-error", classes="storage-error")
                    yield Label("Filesystem", classes="storage-form-label")
                    yield Select(FILESYSTEMS, value="btrfs", allow_blank=False, id="filesystem")
                    yield Label("Mountpoint", classes="storage-form-label")
                    yield Input(placeholder="/, /home, /boot, swap…", id="mountpoint")
                    yield Label("Partition flags (comma-separated)", classes="storage-form-label")
                    yield Input(placeholder="boot, esp", id="flags")
                elif self.kind == "LUKS":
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
                yield Button(
                    "Create",
                    id="create",
                    variant="primary",
                    disabled=self.kind == "Volume",
                )
        yield Footer()

    def on_mount(self) -> None:
        self.update_create_button()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "size":
            self.update_create_button()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "action":
            size_input = self.query_one("#size", Input)
            if event.value in {"preserve", "format"}:
                if self.existing_limit_bytes:
                    size_input.value = f"{self.existing_limit_bytes}B"
                size_input.disabled = True
            else:
                size_input.disabled = False
                if size_input.value.endswith("B") and size_input.value[:-1].isdigit():
                    size_input.value = ""
            self.update_create_button()

    def current_size_limit(self) -> int | None:
        if self.kind != "Volume":
            return None
        action = self.query_one("#action", Select).value
        if action in {"preserve", "format"}:
            return self.existing_limit_bytes
        return self.size_limit_bytes

    def update_create_button(self) -> Any:
        if self.kind != "Volume":
            return True
        widget = self.query_one("#size", Input)
        error = self.query_one("#size-error", Static)
        limit = self.current_size_limit()
        try:
            if limit is None or limit <= 0:
                raise SizeExpressionError("Unable to determine the available size limit.")
            parse_size_expression(widget.value, limit, sector_size=self.sector_size)
        except SizeExpressionError as exc:
            widget.add_class("invalid")
            error.update(str(exc))
            self.query_one("#create", Button).disabled = True
            return None
        widget.remove_class("invalid")
        error.update("")
        self.query_one("#create", Button).disabled = False
        return True

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        if self.kind == "Volume":
            if not self.update_create_button():
                return
            parsed_size = parse_size_expression(
                self.query_one("#size", Input).value,
                self.current_size_limit() or 0,
                sector_size=self.sector_size,
            )
        else:
            parsed_size = None
        result: dict[str, Any] = {"kind": self.kind.lower()}
        for key in ("name", "mountpoint", "flags"):
            try:
                result[key] = self.query_one(f"#{key}", Input).value.strip()
            except Exception:
                pass
        for key in ("action", "filesystem", "container-type"):
            try:
                result[key.replace("-", "_")] = str(self.query_one(f"#{key}", Select).value)
            except Exception:
                pass
        if parsed_size is not None:
            if result.get("action", "create") == "create":
                result["size_input"] = parsed_size.expression
            result["size_bytes"] = parsed_size.size_bytes
            result["size"] = format_bytes(parsed_size.size_bytes)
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


class StorageEditorScreen(StorageExitMixin, ModalScreen[list[dict[str, Any]]]):
    """Edit a storage layout draft without touching real devices."""

    CSS = """
    StorageEditorScreen #storage-shell { height: 1fr; padding: 1 3; }
    #storage-tree { height: 1fr; min-height: 5; border: round $primary; padding: 1 2; }
    #storage-actions { height: auto; margin-top: 1; }
    #storage-actions Button { min-width: 12; }
    #storage-footer { height: auto; margin-top: 1; }
    #storage-footer Button { min-width: 16; }
    #storage-refresh { width: auto; min-width: 12; }
    .storage-muted { color: $text-muted; }
    """

    def __init__(self, layout: list[dict[str, Any]] | None, disk: str):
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
            yield Tree(self.disk, id="storage-tree")
            with Horizontal(id="storage-actions"):
                yield Button("Create", id="create", variant="primary")
                yield Button("Delete", id="delete")
                yield Button("Rename", id="rename")
                yield Button("Format", id="format")
                yield Button("Resize", id="resize")
                yield Button("Mountpoint", id="mountpoint")
                yield Button("Flags", id="flags")
                yield Button("Delete all", id="delete-all", variant="error")
                yield Button("Initialize", id="initialize")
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
        tree = self.query_one("#storage-tree", Tree)
        tree.clear()
        tree.root.set_label(self.disk)
        tree.root.data = None
        tree.root.allow_expand = False
        tree.root.expand()

        nodes: dict[str, Any] = {}
        for index, item in enumerate(self.storage_layout):
            kind = item.get("kind", "volume")
            device = item.get("device") or item.get("name") or f"{kind} {index + 1}"
            size = format_bytes(int(item["size_bytes"])) if item.get("size_bytes") is not None else (item.get("size") or "")
            filesystem = item.get("filesystem") or ""
            mountpoint = item.get("mountpoint") or ""
            display_kind = self.display_kind(kind)
            label = " · ".join(
                part for part in (device, size, filesystem, mountpoint, display_kind) if part
            )
            parent_path = item.get("parent") or ""
            parent_node = nodes.get(parent_path, tree.root)
            node = parent_node.add(
                label,
                data=index,
                expand=True,
                allow_expand=False,
            )
            nodes[item.get("device") or device] = node
        if self.storage_layout:
            tree.select_node(tree.root.children[0])
            self.update_context_actions(0)
        else:
            self.update_context_actions(None)

    @staticmethod
    def display_kind(kind: str) -> str:
        return {
            "disk": "Disk",
            "partition": "Volume",
            "part": "Volume",
            "volume": "Volume",
            "crypt": "Volume",
            "luks": "LUKS",
            "lvm": "Logical Volume",
            "vg": "LVM Volume Group",
            "lv": "Logical Volume",
        }.get(kind.lower(), kind.upper())

    def update_context_actions(self, index: int | None) -> None:
        selected = self.storage_layout[index] if index is not None and 0 <= index < len(self.storage_layout) else None
        kind = (selected or {}).get("kind", "").lower()
        visible = {
            "create": selected is None or kind in {"disk", "partition", "crypt", "luks", "vg"},
            "delete": kind in {"partition", "volume", "crypt", "luks", "lvm", "vg", "lv"},
            "rename": kind in {"partition", "volume", "crypt", "luks", "lvm", "vg", "lv"},
            "format": kind in {"partition", "volume", "lvm", "lv"},
            "resize": kind in {"partition", "volume", "lvm", "lv"},
            "mountpoint": kind in {"partition", "volume", "lvm", "lv"},
            "flags": kind == "partition",
            "delete-all": kind == "disk",
            "initialize": kind == "disk",
        }
        for action, show in visible.items():
            self.query_one(f"#{action}", Button).display = show

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        index = event.node.data
        self.update_context_actions(index if isinstance(index, int) else None)

    def selected_item(self) -> tuple[int, dict[str, Any]] | None:
        node = self.query_one("#storage-tree", Tree).cursor_node
        if node is None or not isinstance(node.data, int):
            return None
        index = node.data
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
        elif action == "delete-all":
            selected = self.selected_item()
            if selected and selected[1].get("kind") == "disk":
                self.storage_layout = [item for item in self.storage_layout if item.get("kind") == "disk"]
                self.has_local_edits = True
                self.refresh_layout()
                self.notify("All child storage objects removed from the draft. The disk itself is retained.")
        elif action == "initialize":
            selected = self.selected_item()
            if selected and selected[1].get("kind") == "disk":
                self.app.push_screen(
                    StoragePropertyDialog("Partition table", "partition_table", selected[1].get("partition_table", "gpt"), [("GPT", "gpt"), ("MBR", "mbr")]),
                    callback=lambda result: self.property_result(selected[0], result),
                )
        elif action in ("delete", "rename", "format", "resize", "mountpoint", "flags"):
            selected = self.selected_item()
            if not selected:
                self.notify("Select a storage object first.", severity="warning")
                return
            index, item = selected
            if action == "delete":
                selected_device = item.get("device", "")
                removed_devices = {selected_device}
                remaining: list[dict[str, str]] = []
                for candidate in self.storage_layout:
                    candidate_device = candidate.get("device", "")
                    if candidate_device in removed_devices or candidate.get("parent", "") in removed_devices:
                        if candidate_device:
                            removed_devices.add(candidate_device)
                    else:
                        remaining.append(candidate)
                self.storage_layout = remaining
                self.has_local_edits = True
                self.refresh_layout()
                self.notify("Selected object and its child objects removed from the draft. No disk was changed.")
                return
            field = {"rename": "name", "format": "filesystem", "resize": "size", "mountpoint": "mountpoint", "flags": "flags"}[action]
            title = {"rename": "Rename storage object", "format": "Select filesystem", "resize": "Set size", "mountpoint": "Assign mountpoint", "flags": "Edit partition flags"}[action]
            choices = FILESYSTEMS if action == "format" else None
            current = item.get(field, "")
            size_limit = None
            if action == "resize":
                parent_device = item.get("parent", "")
                free_bytes = self.available_size_bytes(parent_device) or 0
                size_limit = free_bytes + int(item.get("size_bytes") or 0)
                current = str(item.get("size_bytes") or 0)
                parent_record = next((candidate for candidate in self.storage_layout if candidate.get("device") == parent_device), item)
                sector_size = int(parent_record.get("sector_size") or item.get("sector_size") or 512)
            else:
                sector_size = 512
            self.app.push_screen(
                StoragePropertyDialog(title, field, current, choices, size_limit, sector_size),
                callback=lambda result: self.property_result(index, result),
            )

    def available_size_bytes(self, parent_device: str) -> int | None:
        parent = next((item for item in self.storage_layout if item.get("device") == parent_device), None)
        if parent is None or parent.get("size_bytes") is None:
            return None
        capacity = int(parent["size_bytes"])
        parent_kind = parent.get("kind", "")
        counted_kinds = {"partition", "volume", "luks"} if parent_kind == "disk" else {"lvm", "lv", "volume"}
        used = sum(
            int(item.get("size_bytes") or 0)
            for item in self.storage_layout
            if item.get("parent") == parent_device and (item.get("kind") in counted_kinds or (parent_kind == "disk" and item.get("block_type") == "part"))
        )
        return max(0, capacity - used)

    def create_menu_result(self, kind: str | None) -> None:
        if kind:
            selected = self.selected_item()
            parent = dict(selected[1]) if selected else None
            if parent is not None:
                parent_kind = parent.get("kind", "")
                parent_device = parent.get("device", "") if parent_kind in {"disk", "vg"} else parent.get("parent", "")
                size_limit = self.available_size_bytes(parent_device)
                existing_limit = int(parent.get("size_bytes") or 0)
                parent_record = next((item for item in self.storage_layout if item.get("device") == parent_device), parent)
                sector_size = int(parent_record.get("sector_size") or parent.get("sector_size") or 512)
            else:
                size_limit = None
                existing_limit = None
                sector_size = 512
            self.app.push_screen(
                CreateStorageDialog(kind, size_limit, existing_limit, sector_size),
                callback=lambda result: self.create_result(result, parent),
            )

    def create_result(
        self,
        result: dict[str, str] | None,
        selected_parent: dict[str, str] | None = None,
    ) -> None:
        if not result:
            return

        if result.get("kind") == "volume":
            if selected_parent is None:
                self.notify("Select a parent disk or existing volume first.", severity="warning")
                return

            operation = result.get("action", "create")
            if operation in {"preserve", "format"}:
                device = selected_parent.get("device", "")
                parent_device = selected_parent.get("parent", "")
            else:
                selected_kind = selected_parent.get("kind", "")
                if selected_kind == "disk":
                    parent_device = selected_parent.get("device", "")
                elif selected_kind in {"partition", "volume"}:
                    parent_device = selected_parent.get("parent", "")
                elif selected_kind == "vg":
                    parent_device = selected_parent.get("device", "")
                else:
                    parent_device = ""

                if not parent_device:
                    self.notify("Select a disk or volume group to create a new volume.", severity="warning")
                    return

                if selected_kind == "vg":
                    name = self.next_logical_volume_name(parent_device)
                    result["name"] = name
                    device = f"/dev/{parent_device.rsplit('/', 1)[-1]}/{name}"
                else:
                    device = self.next_partition_device(parent_device)

            if not device:
                self.notify("Unable to determine the target device for this volume.", severity="error")
                return

            result["device"] = device
            result["parent"] = parent_device

        elif result.get("kind") == "luks":
            if selected_parent is None:
                self.notify("Select a backing volume before creating a LUKS container.", severity="warning")
                return

            backing_device = selected_parent.get("device", "")
            parent_kind = selected_parent.get("kind", "")
            if not backing_device or parent_kind not in {"partition", "volume", "lvm", "lv"}:
                self.notify("Select a partition or logical volume to use as the LUKS backing device.", severity="warning")
                return

            mapper_name = result.get("name", "").strip()
            if not mapper_name:
                mapper_name = self.next_luks_mapper_name()
            result["name"] = mapper_name
            result["backing_device"] = backing_device
            result["parent"] = backing_device
            result["device"] = f"/dev/mapper/{mapper_name}"

        self.storage_layout.append(result)
        self.has_local_edits = True
        self.refresh_layout()
        self.notify(f"{result['kind'].upper()} added to the draft. No disk was changed.")

    def next_luks_mapper_name(self) -> str:
        used = {
            item.get("device", "")
            for item in self.storage_layout
        }
        number = 1
        while f"/dev/mapper/cryptroot{number}" in used:
            number += 1
        return f"cryptroot{number}"

    def next_partition_device(self, disk: str) -> str:
        import re

        pattern = re.compile(re.escape(disk) + r"p?(\d+)$")
        used = {
            int(match.group(1))
            for item in self.storage_layout
            if (match := pattern.fullmatch(item.get("device", "")))
        }
        number = 1
        while number in used:
            number += 1
        suffix = "p" if disk[-1:].isdigit() else ""
        return f"{disk}{suffix}{number}"

    def next_logical_volume_name(self, group_device: str) -> str:
        prefix = f"/dev/{group_device.rsplit('/', 1)[-1]}/"
        used = {
            item.get("device", "")[len(prefix):]
            for item in self.storage_layout
            if item.get("device", "").startswith(prefix)
        }
        number = 1
        while f"volume{number}" in used:
            number += 1
        return f"volume{number}"

    def property_result(self, index: int, result: dict[str, Any] | None) -> None:
        if result and index < len(self.storage_layout):
            self.storage_layout[index].update(result)
            self.has_local_edits = True
            self.refresh_layout()
