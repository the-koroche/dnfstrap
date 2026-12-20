"""Archinstall-like disk configuration screens for dnfstrap.

These screens only build an in-memory storage plan. They never alter block devices.
"""
from __future__ import annotations

from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, ListItem, ListView, Select, Static, TextArea


def _size(value: int) -> str:
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TiB"


def _parse_size_bytes(value: str) -> int:
    normalized = value.strip().lower().replace(" ", "")
    for suffix, multiplier in (("tib", 1024**4), ("gib", 1024**3), ("mib", 1024**2), ("kib", 1024)):
        if normalized.endswith(suffix):
            return int(float(normalized[:-len(suffix)]) * multiplier)
    return 0


def _normalize_flags(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [flag.strip() for flag in value.split(",") if flag.strip()]
    if isinstance(value, (list, tuple, set)):
        return [str(flag).strip() for flag in value if str(flag).strip()]
    return []


class ChoiceScreen(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Back")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    CSS = """
    ChoiceScreen { align: center middle; }
    #choice-frame { width: 76%; max-height: 85%; border: round $primary; background: $surface; padding: 1 2; }
    #choice-list { height: 1fr; min-height: 8; }
    """
    def __init__(self, title: str, choices: list[tuple[str, str]], selected: str | None = None):
        super().__init__()
        self.title_text = title
        self.choices = choices
        self.selected = selected

    def compose(self) -> ComposeResult:
        with Vertical(id="choice-frame"):
            yield Static(self.title_text)
            yield ListView(*(ListItem(Label(label)) for label, _ in self.choices), id="choice-list")
            with Horizontal():
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        if self.selected is not None:
            for index, (_, value) in enumerate(self.choices):
                if value == self.selected:
                    self.query_one("#choice-list", ListView).index = index
                    break

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "choice-list" or event.list_view.index is None:
            return
        self.dismiss(self.choices[event.list_view.index][1])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)


class PartitionEditorScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Back")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    CSS = """
    PartitionEditorScreen { align: center middle; }
    #partition-frame { width: 78%; height: 88%; border: round $primary; background: $surface; padding: 1 2; }
    #partition-fields { height: 1fr; }
    .field-label { margin-top: 1; color: $text-muted; }
    """
    def __init__(self, title: str, values: dict[str, Any] | None = None):
        super().__init__()
        self.title_text = title
        self.values = values or {}

    def compose(self) -> ComposeResult:
        fs = self.values.get("filesystem") or "unknown"
        with Vertical(id="partition-frame"):
            yield Static(self.title_text)
            with VerticalScroll(id="partition-fields"):
                yield Label("Mountpoint", classes="field-label")
                yield Input(value=str(self.values.get("mountpoint", "/")), id="mountpoint")
                yield Label("Size (e.g. 1GiB, 50GiB, rest, existing)", classes="field-label")
                yield Input(value=str(self.values.get("size", "rest")), id="size")
                yield Label("Filesystem", classes="field-label")
                yield Select(
                    [("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs"),
                     ("EFI System (FAT32)", "vfat"), ("Swap", "swap"),
                     ("NTFS", "ntfs"), ("exFAT", "exfat"), ("Unknown / unformatted", "unknown")],
                    value=fs, allow_blank=False, id="filesystem",
                )
                yield Label("Partition flags (comma-separated)", classes="field-label")
                yield Input(value=",".join(_normalize_flags(self.values.get("flags"))), id="flags")
                yield Label("Btrfs subvolumes (name:mountpoint; one per line)", classes="field-label")
                yield Static("Example: @root:/\\n@home:/home\\n@var_log:/var/log", classes="hint")
                yield TextArea(str(self.values.get("subvolumes", "")), id="subvolumes")
            with Horizontal():
                yield Button("Save", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        if event.button.id != "save":
            return
        size = self.query_one("#size", Input).value.strip()
        if not size:
            self.notify("Partition size is required.", severity="error")
            return
        mount = self.query_one("#mountpoint", Input).value.strip() or "none"
        flags = _normalize_flags(self.query_one("#flags", Input).value)
        self.dismiss({
            "mountpoint": mount,
            "size": size,
            "filesystem": self.query_one("#filesystem", Select).value,
            "flags": flags,
            "subvolumes": self.query_one("#subvolumes", TextArea).text,
        })


class PartitioningScreen(ModalScreen[dict[str, Any] | None]):
    """Interactive partition list. Selecting a free extent creates a proposed partition."""
    BINDINGS = [("escape", "cancel", "Back")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    CSS = """
    PartitioningScreen { align: center middle; }
    #partitioning-frame { width: 94%; height: 92%; border: round $primary; background: $surface; padding: 1 2; }
    #segment-list { height: 1fr; min-height: 8; }
    #segment-info { height: 5; border-top: solid $primary; padding-top: 1; color: $text-muted; }
    #partition-actions { height: auto; }
    """
    def __init__(self, disk: dict[str, Any], initial: list[dict[str, Any]] | None = None):
        super().__init__()
        self.disk = disk
        self.partitions = []
        for original in (initial if initial is not None else disk.get("partitions", [])):
            part = dict(original)
            if "mountpoint" not in part:
                mounts = [mount for mount in (part.get("mountpoints") or []) if mount]
                part["mountpoint"] = mounts[0] if mounts else "none"
            if "size" not in part and part.get("size_bytes"):
                part["size"] = _size(int(part["size_bytes"]))
            part["filesystem"] = part.get("filesystem") or "unknown"
            part["flags"] = _normalize_flags(part.get("flags"))
            self.partitions.append(part)
        self.selected = 0

    def _rows(self) -> list[dict[str, Any]]:
        rows = []
        used_bytes = 0
        for index, part in enumerate(self.partitions):
            rows.append({"kind": "partition", "partition_index": index, **part})
            used_bytes += int(part.get("size_bytes") or 0)
        # Existing partition offsets are not modified or inferred. Until a full
        # geometry model is added, expose the unallocated capacity as one
        # aggregate free-space entry rather than pretending to know its location.
        free_bytes = max(0, int(self.disk.get("size_bytes", 0)) - used_bytes)
        if free_bytes:
            rows.append({"kind": "free", "device": "new", "mountpoint": "none",
                         "size": _size(free_bytes), "size_bytes": free_bytes,
                         "filesystem": "unknown", "flags": []})
        if not rows:
            rows.append({"kind": "free", "device": "new", "mountpoint": "none",
                         "size": _size(self.disk.get("size_bytes", 0)), "filesystem": "unknown", "flags": []})
        return rows

    def compose(self) -> ComposeResult:
        with Vertical(id="partitioning-frame"):
            yield Static(f"Partition management: {self.disk['device']} — {self.disk.get('model') or 'Unknown'}")
            yield Static(f"Total capacity: {_size(self.disk.get('size_bytes', 0))}")
            yield ListView(id="segment-list")
            yield Static("", id="segment-info")
            with Horizontal(id="partition-actions"):
                yield Button("Add partition", id="add", variant="primary")
                yield Button("Edit selected", id="edit")
                yield Button("Delete selected", id="delete")
                yield Button("Toggle format", id="format")
                yield Button("Suggest layout", id="suggest")
                yield Button("Remove added", id="clear-added")
                yield Button("Back to disk selection", id="back-disk")
                yield Button("Done", id="done", variant="primary")

    def on_mount(self) -> None:
        self.run_worker(self.refresh_rows())

    async def refresh_rows(self) -> None:
        listing = self.query_one("#segment-list", ListView)
        await listing.clear()
        items = []
        for row in self._rows():
            if row["kind"] == "free":
                label = f"FREE SPACE    {row['size']}"
            else:
                flags = ",".join(row.get("flags", [])) or "—"
                label = (f"{row.get('device', 'new')}    {row.get('mountpoint', 'none')}    "
                         f"{row.get('size', 'existing')}    {row.get('filesystem', 'unknown')}    {flags}")
            items.append(ListItem(Label(label)))
        await listing.extend(items)
        if items:
            listing.index = min(self.selected, len(items) - 1)
        self.update_info()

    def update_info(self) -> None:
        rows = self._rows()
        index = self.query_one("#segment-list", ListView).index or 0
        row = rows[index] if index < len(rows) else rows[0]
        if row["kind"] == "free":
            info = "Free space selected. Add partition creates a proposed partition in this area."
        else:
            info = (f"Device: {row.get('device')} | Mountpoint: {row.get('mountpoint')} | "
                    f"Filesystem: {row.get('filesystem')} | Flags: {','.join(row.get('flags', [])) or 'none'}")
        self.query_one("#segment-info", Static).update(info)

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view.id == "segment-list":
            self.update_info()

    def _selected_index(self) -> int:
        return self.query_one("#segment-list", ListView).index or 0

    def _selected_partition_index(self) -> int | None:
        rows = self._rows()
        row_index = self._selected_index()
        if row_index >= len(rows) or rows[row_index]["kind"] == "free":
            return None
        return int(rows[row_index]["partition_index"])

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "segment-list":
            return
        row = self._rows()[self._selected_index()]
        if row["kind"] == "free":
            self.open_partition_editor(None, {"size": row.get("size", "rest"), "size_bytes": row.get("size_bytes", 0), "mountpoint": "none", "filesystem": "btrfs", "flags": "format"})
        else:
            self.open_partition_actions()

    def open_partition_editor(self, index: int | None, initial: dict[str, Any] | None = None) -> None:
        current = self.partitions[index] if index is not None else initial
        self.app.push_screen(
            PartitionEditorScreen("Create partition" if current is None else "Edit partition", current),
            callback=lambda result, idx=index, initial_values=initial: self.apply_partition_edit(idx, result, initial_values),
        )

    def apply_partition_edit(self, index: int | None, result: dict[str, Any] | None, initial: dict[str, Any] | None = None) -> None:
        if result is None:
            return
        if index is None:
            result["device"] = "new"
            parsed_size = _parse_size_bytes(result["size"])
            result["size_bytes"] = parsed_size or int((initial or {}).get("size_bytes") or 0)
            self.partitions.append(result)
            self.selected = len(self.partitions) - 1
        else:
            original = self.partitions[index]
            result["device"] = original.get("device", "new")
            result["size_bytes"] = original.get("size_bytes", _parse_size_bytes(result["size"]))
            if "start_sector" in original:
                result["start_sector"] = original["start_sector"]
            self.partitions[index] = result
            self.selected = index
        self.run_worker(self.refresh_rows())

    def open_partition_actions(self) -> None:
        index = self._selected_partition_index()
        if index is None:
            return
        self.app.push_screen(
            ChoiceScreen("Partition actions", [
                ("Assign / change mountpoint", "edit"),
                ("Change filesystem and flags", "filesystem"),
                ("Mark / unmark for formatting", "format"),
                ("Mark / unmark as bootable", "boot"),
                ("Mark / unmark as EFI System Partition", "esp"),
                ("Mark / unmark as compressed", "compress"),
                ("Mark / unmark as nodatacow", "nodatacow"),
                ("Edit Btrfs subvolumes", "subvolumes"),
                ("Delete partition from proposed layout", "delete"),
                ("Cancel", "cancel"),
            ]),
            callback=lambda action, idx=index: self.apply_partition_action(idx, action),
        )

    def apply_partition_action(self, index: int, action: str | None) -> None:
        if action in (None, "cancel") or index >= len(self.partitions):
            return
        if action in ("edit", "filesystem"):
            self.open_partition_editor(index)
        elif action == "format":
            flags = _normalize_flags(self.partitions[index].get("flags"))
            if "format" in flags:
                flags.remove("format")
                if "noformat" not in flags:
                    flags.append("noformat")
            else:
                flags = [flag for flag in flags if flag != "noformat"]
                flags.append("format")
            self.partitions[index]["flags"] = flags
            self.run_worker(self.refresh_rows())
        elif action in {"boot", "esp", "compress", "nodatacow"}:
            flag = {"boot": "boot", "esp": "esp", "compress": "compress", "nodatacow": "nodatacow"}[action]
            flags = _normalize_flags(self.partitions[index].get("flags"))
            if flag in flags:
                flags.remove(flag)
            else:
                flags.append(flag)
            self.partitions[index]["flags"] = flags
            self.run_worker(self.refresh_rows())
        elif action == "subvolumes":
            self.open_partition_editor(index)
        elif action == "delete":
            self.partitions.pop(index)
            self.selected = max(0, index - 1)
            self.run_worker(self.refresh_rows())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        index = self._selected_partition_index()
        if event.button.id == "back-disk":
            self.dismiss({"_action": "reselect_disk"})
        elif event.button.id == "done":
            self.dismiss({"partitions": self.partitions})
        elif event.button.id == "add":
            self.open_partition_editor(None)
        elif event.button.id == "edit" and index is not None:
            self.open_partition_editor(index)
        elif event.button.id == "delete" and index is not None:
            self.partitions.pop(index)
            self.selected = max(0, index - 1)
            self.run_worker(self.refresh_rows())
        elif event.button.id == "format" and index is not None:
            self.apply_partition_action(index, "format")
        elif event.button.id == "suggest":
            self.partitions = [
                {"device": "new", "mountpoint": "/boot/efi", "size": "1GiB", "size_bytes": 1024**3, "filesystem": "vfat", "flags": ["esp", "boot", "format"]},
                {"device": "new", "mountpoint": "/", "size": "rest", "size_bytes": 0, "filesystem": "btrfs", "flags": ["format"]},
            ]
            self.selected = 0
            self.run_worker(self.refresh_rows())
        elif event.button.id == "clear-added":
            self.partitions = [part for part in self.partitions if part.get("device") != "new"]
            self.selected = 0
            self.run_worker(self.refresh_rows())


class DiskConfigurationScreen(ModalScreen[dict[str, Any] | None]):
    """Top-level disk submenu matching Archinstall's menu hierarchy."""
    BINDINGS = [("escape", "cancel", "Back")]

    def action_cancel(self) -> None:
        self.dismiss(None)

    CSS = """
    DiskConfigurationScreen { align: center middle; }
    #disk-config-frame { width: 92%; height: 90%; border: round $primary; background: $surface; padding: 1 2; }
    #disk-config-layout { height: 1fr; }
    #disk-config-menu { width: 42%; border: round $primary; }
    #disk-config-preview { width: 1fr; border: round $primary; padding: 1 2; }
    #disk-config-actions { height: auto; }
    """
    MENU = [
        ("Partitioning", "partitioning"),
        ("LVM", "lvm"),
        ("Disk encryption", "encryption"),
        ("Btrfs snapshots", "snapshots"),
    ]

    def __init__(self, values: dict[str, Any], disks: list[dict[str, Any]]):
        super().__init__()
        self.values = dict(values)
        self.disks = disks

    def compose(self) -> ComposeResult:
        with Vertical(id="disk-config-frame"):
            yield Static("Disk configuration")
            with Horizontal(id="disk-config-layout"):
                yield ListView(*(ListItem(Label(label)) for label, _ in self.MENU), id="disk-config-menu")
                yield Static(self.preview(), id="disk-config-preview")
            with Horizontal(id="disk-config-actions"):
                yield Button("Save", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def preview(self) -> str:
        device = self.values.get("disk_device") or "Not selected"
        mode = self.values.get("partition_mode", "Not configured")
        parts = self.values.get("partition_entries", [])
        return (
            f"Target disk: {device}\n"
            f"Partitioning: {mode}\n"
            f"Filesystem: {self.values.get('filesystem', 'btrfs')}\n"
            f"Encryption: {self.values.get('encryption', 'none')}\n"
            f"LVM: {self.values.get('lvm', 'none')}\n"
            f"Btrfs snapshots: {self.values.get('snapshots', 'none')}\n\n"
            f"Proposed partitions: {len(parts)}\n\n"
            "This is a configuration preview only. No disk changes are performed."
        )

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "disk-config-menu" or event.list_view.index is None:
            return
        key = self.MENU[event.list_view.index][1]
        if key == "partitioning":
            self.choose_partitioning()
        elif key == "lvm":
            self.choose_option("LVM", [("Disabled", "none"), ("LVM", "lvm")], "lvm")
        elif key == "encryption":
            self.choose_option("Disk encryption", [("Disabled", "none"), ("LUKS2", "luks2")], "encryption")
        elif key == "snapshots":
            self.choose_option("Btrfs snapshots", [("Disabled", "none"), ("Snapper", "snapper")], "snapshots")

    def choose_option(self, title: str, choices: list[tuple[str, str]], key: str) -> None:
        self.app.push_screen(ChoiceScreen(title, choices, self.values.get(key)),
                             callback=lambda value: self.set_value(key, value))

    def set_value(self, key: str, value: str | None) -> None:
        if value is not None:
            self.values[key] = value
            self.query_one("#disk-config-preview", Static).update(self.preview())

    def choose_partitioning(self) -> None:
        self.app.push_screen(
            ChoiceScreen("Select a disk configuration", [
                ("Use a best-effort default partition layout", "guided"),
                ("Manual partitioning", "manual"),
                ("Use existing mountpoint (leave disks untouched)", "mountpoint"),
            ], self.values.get("partition_mode")),
            callback=self.partitioning_mode_selected,
        )

    def partitioning_mode_selected(self, mode: str | None) -> None:
        if mode is None:
            return
        self.values["partition_mode"] = mode
        if mode == "mountpoint":
            self.app.push_screen(
                PartitionEditorScreen("Existing mountpoint", {
                    "mountpoint": self.values.get("mount_root", "/mnt/sysroot"),
                    "size": "existing", "filesystem": "btrfs", "flags": "",
                }),
                callback=self.mountpoint_selected,
            )
        else:
            self.choose_disk(mode)

    def mountpoint_selected(self, result: dict[str, Any] | None) -> None:
        if result is not None:
            self.values["mount_root"] = result["mountpoint"]
            self.values["disk_device"] = "@mountpoint"
            self.query_one("#disk-config-preview", Static).update(self.preview())

    def choose_disk(self, mode: str) -> None:
        choices = [
            (f"{disk['device']} — {disk.get('model') or 'Unknown'} — {_size(disk.get('size_bytes', 0))}", disk["device"])
            for disk in self.disks
        ]
        if not choices:
            self.notify("No writable disks were detected.", severity="warning")
            return
        self.app.push_screen(
            ChoiceScreen("Select target disk", choices, self.values.get("disk_device")),
            callback=lambda device: self.disk_selected(mode, device),
        )

    def disk_selected(self, mode: str, device: str | None) -> None:
        if device is None:
            return
        self.values["disk_device"] = device
        disk = next((item for item in self.disks if item["device"] == device), None)
        if disk is None:
            return
        if mode == "manual":
            self.app.push_screen(
                PartitioningScreen(disk, self.values.get("partition_entries")),
                callback=self.manual_layout_selected,
            )
        else:
            self.app.push_screen(
                ChoiceScreen("Root filesystem", [("Btrfs", "btrfs"), ("ext4", "ext4"), ("XFS", "xfs")],
                             self.values.get("filesystem", "btrfs")),
                callback=self.guided_filesystem_selected,
            )

    def guided_filesystem_selected(self, filesystem: str | None) -> None:
        if filesystem is None:
            return
        self.values["filesystem"] = filesystem
        self.values["partition_entries"] = [
            {"device": "new", "mountpoint": "/boot/efi", "size": "1GiB", "filesystem": "vfat", "flags": ["esp", "format"]},
            {"device": "new", "mountpoint": "/", "size": "rest", "filesystem": filesystem, "flags": ["format"]},
        ]
        self.query_one("#disk-config-preview", Static).update(self.preview())

    def manual_layout_selected(self, result: dict[str, Any] | None) -> None:
        if result is None:
            return
        if result.get("_action") == "reselect_disk":
            self.choose_disk("manual")
            return
        self.values["partition_entries"] = result["partitions"]
        self.query_one("#disk-config-preview", Static).update(self.preview())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "save":
            self.dismiss(self.values)
