"""Guided configuration wizard. This prototype never installs or modifies a system."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import json
import subprocess
import yaml
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Footer, Header, Input, Label, Select, Static, TextArea

from .storage_ui import StorageEditorScreen


LOCALE_DIR = Path(__file__).resolve().parent / "locales"


def load_messages(language: str) -> dict[str, str]:
    path = LOCALE_DIR / language / "messages.json"
    if not path.is_file():
        path = LOCALE_DIR / "en_US" / "messages.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


PAGES: list[dict[str, Any]] = [
    {
        "title": "Installer language",
        "description": "Choose the language used by the dnfstrap interface. This does not affect the installed system language.",
        "fields": [
            {"id": "installer_language", "label": "Language", "kind": "select", "choices": [("English", "en_US")], "default": "en_US"},
        ],
    },
    {
        "title": "Disk configuration",
        "description": "Choose the installation target, inspect its existing storage layout and edit an in-memory draft. No disk changes are performed.",
        "fields": [
            {"id": "install_target", "label": "Installation target", "kind": "select", "choices": [("Physical disk", "disk"), ("Existing mountpoints", "mountpoints"), ("Directory (bootstrap)", "directory")], "default": "disk"},
            {"id": "target_disk", "label": "Target disk", "kind": "disk_select", "default": "", "visible_if": {"install_target": "disk"}},
            {"id": "bootstrap_directory", "label": "Bootstrap directory", "kind": "input", "default": "/mnt/fedora-root", "visible_if": {"install_target": "directory"}},
            {"id": "mountpoints", "label": "Existing mountpoints (one per line, e.g. /dev/sda2 /)", "kind": "textarea", "default": "", "visible_if": {"install_target": "mountpoints"}},
        ],
    },
    {
        "title": "Users & authentication",
        "description": "Choose how administrative access and regular accounts should be configured. Passwords are deliberately not collected in this UX prototype.",
        "fields": [
            {"id": "root_account", "label": "Root account", "kind": "select", "choices": [("Locked", "locked"), ("Enable root account", "enabled")], "default": "locked"},
            {"id": "root_password_policy", "label": "Root password", "kind": "select", "choices": [("Ask during installation", "prompt"), ("No root password", "none")], "default": "none", "visible_if": {"root_account": "enabled"}},
            {"id": "users", "label": "User accounts (one username per line)", "kind": "textarea", "default": ""},
            {"id": "sudo_users", "label": "Users granted sudo / wheel access (one per line)", "kind": "textarea", "default": ""},
            {"id": "create_home", "label": "Create home directories", "kind": "checkbox", "default": True},
        ],
    },
    {
        "title": "Time & locale",
        "description": "These settings apply to the target Fedora system and are independent of the installer interface language.",
        "fields": [
            {"id": "timezone", "label": "Time zone (Region/City)", "kind": "input", "default": "UTC"},
            {"id": "system_locale", "label": "System locale", "kind": "select", "choices": [("English (United States)", "en_US.UTF-8"), ("English (United Kingdom)", "en_GB.UTF-8"), ("Russian", "ru_RU.UTF-8")], "default": "en_US.UTF-8"},
            {"id": "keyboard_layout", "label": "Keyboard layout", "kind": "input", "default": "us"},
            {"id": "hardware_clock", "label": "Hardware clock", "kind": "select", "choices": [("UTC", "utc"), ("Local time", "local")], "default": "utc"},
            {"id": "ntp", "label": "Enable network time synchronization (NTP)", "kind": "checkbox", "default": True},
        ],
    },
    {
        "title": "Network configuration",
        "description": "Choose how networking should be prepared in the installed system.",
        "fields": [
            {"id": "network_mode", "label": "Network setup", "kind": "select", "choices": [("Copy current Fedora NetworkManager configuration", "copy_current"), ("Use default NetworkManager configuration", "default"), ("Configure without networking", "offline")], "default": "copy_current"},
            {"id": "network_hostname", "label": "Hostname", "kind": "input", "default": "fedora"},
            {"id": "network_backend", "label": "Network backend", "kind": "select", "choices": [("NetworkManager", "NetworkManager"), ("systemd-networkd", "systemd-networkd")], "default": "NetworkManager", "visible_if": {"network_mode": ["copy_current", "default"]}},
        ],
    },
    {
        "title": "System components",
        "description": "Select system services, common network utilities, and optional firmware groups.",
        "fields": [
            {"id": "audio", "label": "Audio system", "kind": "select", "choices": [("PipeWire", "pipewire"), ("PulseAudio", "pulseaudio"), ("None", "none")], "default": "pipewire"},
            {"id": "bluetooth", "label": "Enable Bluetooth", "kind": "checkbox", "default": False},
            {"id": "cups", "label": "Enable CUPS printing", "kind": "checkbox", "default": False},
            {"id": "internet_utilities", "label": "Internet utilities", "kind": "select", "choices": [("All — commonly used tools and interface utilities", "all"), ("Default — typical desktop/server tools", "default"), ("Minimal — essential connectivity tools only", "minimal")], "default": "default"},
            {"id": "firmware", "label": "Firmware packages", "kind": "multi", "choices": [("AMD graphics", "amd-gpu-firmware"), ("Intel graphics", "intel-gpu-firmware"), ("Intel wireless", "iwlwifi-mvm-firmware"), ("Realtek", "realtek-firmware"), ("Atheros", "atheros-firmware"), ("Broadcom", "brcmfmac-firmware"), ("Qualcomm", "qcom-firmware")], "default": []},
        ],
    },
    {
        "title": "DNF configuration",
        "description": "Set package manager defaults for the target system. These values are only saved to the configuration file.",
        "fields": [
            {"id": "include_dnf", "label": "Include DNF configuration package in the installed system", "kind": "checkbox", "default": True},
            {"id": "parallel_downloads", "label": "Parallel downloads", "kind": "input", "default": "8", "visible_if": {"include_dnf": True}},
            {"id": "assumeyes", "label": "Prefer yes by default (assumeyes)", "kind": "checkbox", "default": True, "visible_if": {"include_dnf": True}},
            {"id": "weak_deps", "label": "Install weak dependencies", "kind": "checkbox", "default": True, "visible_if": {"include_dnf": True}},
            {"id": "fastest_mirror", "label": "Prefer the fastest mirror", "kind": "checkbox", "default": True, "visible_if": {"include_dnf": True}},
            {"id": "third_party", "label": "Enable Fedora third-party repositories", "kind": "checkbox", "default": False, "visible_if": {"include_dnf": True}},
            {"id": "rpm_fusion", "label": "Enable RPM Fusion (free and nonfree)", "kind": "checkbox", "default": False, "visible_if": {"include_dnf": True, "third_party": True}},
            {"id": "copr_repositories", "label": "COPR repositories (one owner/project per line)", "kind": "textarea", "default": "", "visible_if": {"include_dnf": True, "third_party": True}},
            {"id": "extra_repositories", "label": "Additional repository URLs (one per line)", "kind": "textarea", "default": "", "visible_if": {"include_dnf": True, "third_party": True}},
        ],
    },
]


def field_is_visible(field: dict[str, Any], values: dict[str, Any]) -> bool:
    """Return whether a field applies to the current configuration state."""
    conditions = field.get("visible_if", {})
    for key, expected in conditions.items():
        actual = values.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def default_state() -> dict[str, Any]:
    values: dict[str, Any] = {}
    for page in PAGES:
        for field in page["fields"]:
            values[field["id"]] = field.get("default")
    return values


def build_export(values: dict[str, Any]) -> dict[str, Any]:
    """Convert wizard values into a versioned, secret-free declarative YAML document."""
    return {
        "schema_version": 1,
        "installer": {"language": values["installer_language"]},
        "storage": {
            "target": values["install_target"],
            "disk": values["target_disk"] or None if values["install_target"] == "disk" else None,
            "bootstrap_directory": values["bootstrap_directory"] if values["install_target"] == "directory" else None,
            "partitioning": values.get("partitioning", "guided") if values["install_target"] == "disk" else None,
            "manual_layout": [line.strip() for line in values.get("manual_partitions", "").splitlines() if line.strip()] if values["install_target"] == "disk" and values.get("partitioning", "guided") == "manual" else [],
            "partition_table": values.get("partition_table", "gpt") if values["install_target"] == "disk" else None,
            "filesystem": values.get("filesystem", "btrfs") if values["install_target"] == "disk" else None,
            "btrfs_layout": values.get("btrfs_layout", "default") if values["install_target"] == "disk" and values.get("filesystem", "btrfs") == "btrfs" else None,
            "mountpoints": [line.strip() for line in values["mountpoints"].splitlines() if line.strip()] if values["install_target"] == "mountpoints" else [],
            "layout": [
                {
                    key: item[key]
                    for key in ("kind", "device", "parent", "name", "size_input", "filesystem", "mountpoint", "flags", "action", "partition_table", "mapper_name", "container_type", "backing_device")
                    if key in item
                }
                for item in values.get("storage_layout", [])
            ] if values["install_target"] == "disk" else [],
            "encryption": {"enabled": values.get("use_luks", False) if values["install_target"] == "disk" else False, "type": "luks2", "mapper_name": values.get("luks_mapper_name", "fedora-root") if values["install_target"] == "disk" and values.get("use_luks", False) else None},
            "lvm": {"enabled": values.get("use_lvm", False) if values["install_target"] == "disk" else False, "volume_group": values.get("lvm_volume_group", "fedora") if values["install_target"] == "disk" and values.get("use_lvm", False) else None},
            "swap": {"enabled": values.get("use_swap", True) if values["install_target"] == "disk" else False, "type": values.get("swap_type", "zram") if values["install_target"] == "disk" and values.get("use_swap", True) else None, "size": values.get("swap_size", "8GiB") if values["install_target"] == "disk" and values.get("use_swap", True) and values.get("swap_type", "zram") in ("partition", "file") else None},
        },
        "users": {
            "root": {"state": values["root_account"], "password_policy": values["root_password_policy"]},
            "accounts": [line.strip() for line in values["users"].splitlines() if line.strip()],
            "sudo_users": [line.strip() for line in values["sudo_users"].splitlines() if line.strip()],
            "create_home": values["create_home"],
        },
        "system": {
            "timezone": values["timezone"],
            "locale": values["system_locale"],
            "keyboard_layout": values["keyboard_layout"],
            "hardware_clock": values["hardware_clock"],
            "ntp": values["ntp"],
            "hostname": values["network_hostname"],
        },
        "network": {"mode": values["network_mode"], "backend": values["network_backend"]},
        "components": {
            "audio": values["audio"],
            "bluetooth": values["bluetooth"],
            "cups": values["cups"],
            "internet_utilities": values["internet_utilities"],
            "firmware": values["firmware"],
        },
        "dnf": {
            "include_configuration": values["include_dnf"],
            "parallel_downloads": int(values["parallel_downloads"]),
            "assumeyes": values["assumeyes"],
            "install_weak_deps": values["weak_deps"],
            "fastest_mirror": values["fastest_mirror"],
            "third_party_repositories": values["third_party"],
            "rpm_fusion": values["rpm_fusion"],
            "copr": [line.strip() for line in values["copr_repositories"].splitlines() if line.strip()],
            "additional_repositories": [line.strip() for line in values["extra_repositories"].splitlines() if line.strip()],
        },
        "installation": {"implemented": False, "mode": "configuration-only"},
    }


class WizardScreen(ModalScreen):
    """Shared screen behavior for wizard-wide keyboard shortcuts."""

    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True)]

    def action_request_exit(self) -> None:
        self.app.action_request_exit()


class WelcomeScreen(WizardScreen):
    CSS = """
    WelcomeScreen { align: center middle; }
    #welcome-card { width: 76%; height: auto; border: round $primary; padding: 2 4; background: $surface; }
    #welcome-title { text-style: bold; text-align: center; color: $text; }
    #welcome-copy { text-align: center; margin: 1 0 2 0; }
    #welcome-links { text-align: center; color: $text-muted; }
    #welcome-actions { margin-top: 2; height: auto; }
    #welcome-actions Button { width: 1fr; }
    """
    def compose(self) -> ComposeResult:
        messages = load_messages("en_US")
        with Vertical(id="welcome-card"):
            yield Static(messages.get("welcome.title", "Welcome to dnfstrap!"), id="welcome-title")
            yield Static(messages.get("welcome.description", "This wizard will guide you through configuring a Fedora system installation."), id="welcome-copy")
            yield Static("Project: github.com/the-koroche/dnfstrap\nFedora Project: fedoraproject.org", id="welcome-links")
            with Horizontal(id="welcome-actions"):
                yield Button(messages.get("common.exit", "Exit"), id="exit")
                yield Button(messages.get("common.continue", "Continue"), id="continue", variant="primary")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "exit":
            self.app.action_request_exit()
        else:
            self.dismiss("continue")


class ConfirmExitScreen(WizardScreen):
    """Ask before closing the wizard and discarding the current session."""

    CSS = """
    ConfirmExitScreen { align: center middle; }
    #exit-confirm-card { width: 68%; height: auto; border: round $warning; padding: 2 3; background: $surface; }
    #exit-confirm-title { text-style: bold; color: $text; }
    #exit-confirm-copy { margin: 1 0 2 0; color: $text-muted; }
    #exit-confirm-actions { height: auto; }
    #exit-confirm-actions Button { width: 1fr; }
    """

    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True), ("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(id="exit-confirm-card"):
            yield Static("Exit dnfstrap?", id="exit-confirm-title")
            yield Static(
                "Are you sure you want to exit the installer? "
                "All installation settings from this session will be lost.",
                id="exit-confirm-copy",
            )
            with Horizontal(id="exit-confirm-actions"):
                yield Button("Cancel", id="cancel")
                yield Button("Exit", id="confirm-exit", variant="error")
        yield Footer()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm-exit")


class WizardPage(WizardScreen):
    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True), ("escape", "go_back", "Back")]
    CSS = """
    #page-shell { height: 1fr; padding: 1 3; }
    #page-heading { text-style: bold; color: $text; }
    #page-description { color: $text-muted; margin-bottom: 1; }
    #page-fields { height: 1fr; border: round $primary; padding: 1 2; }
    .field-row { width: 1fr; height: auto; }
    .field-label { margin-top: 1; color: $text; }
    .field-help { color: $text-muted; }
    #page-actions { height: auto; margin-top: 1; }
    #page-actions Button { min-width: 16; }
    #progress { color: $text-muted; }
    """
    def __init__(self, index: int, values: dict[str, Any]):
        super().__init__()
        self.index = index
        self.values = values
        self.definition = PAGES[index]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with Vertical(id="page-shell"):
            yield Static(f"Step {self.index + 2} of {len(PAGES) + 2}  ·  {self.definition['title']}", id="progress")
            yield Static(self.definition["title"], id="page-heading")
            yield Static(self.definition["description"], id="page-description")
            with VerticalScroll(id="page-fields"):
                for field in self.definition["fields"]:
                    key = field["id"]
                    value = self.values.get(key, field.get("default"))
                    with Vertical(id=f"field-row-{key}", classes="field-row"):
                        yield Label(field["label"], classes="field-label")
                        widget_id = f"field-{key}"
                        kind = field["kind"]
                        if kind == "select":
                            yield Select(field["choices"], value=value, allow_blank=False, id=widget_id)
                        elif kind == "disk_select":
                            yield Select([], prompt="Select a disk...", allow_blank=True, id=widget_id)
                        elif kind == "checkbox":
                            yield Checkbox("Enabled", value=bool(value), id=widget_id)
                        elif kind == "multi":
                            for label, choice in field["choices"]:
                                yield Checkbox(label, value=choice in (value or []), id=f"{widget_id}-{choice}")
                        elif kind == "textarea":
                            yield TextArea(str(value or ""), id=widget_id)
                        else:
                            yield Input(value=str(value or ""), id=widget_id)
                        if self.index == 1 and key == "target_disk":
                            with Horizontal():
                                yield Button("Refresh disks", id="refresh-disks")
                                yield Button("Partition Disk...", id="partition-editor", variant="primary")
            with Horizontal(id="page-actions"):
                yield Button("Back", id="back")
                yield Button("Continue", id="next", variant="primary")
        yield Footer()

    def action_go_back(self) -> None:
        self.dismiss({"_navigation": "back"})

    def on_mount(self) -> None:
        self.refresh_field_visibility()
        if self.index == 1:
            self.scan_target_disks()

    def scan_target_disks(self) -> None:
        from .storage_ui import scan_physical_disks

        selector = self.query_one("#field-target_disk", Select)
        current = selector.value
        previous = current if isinstance(current, str) else self.values.get("target_disk", "")
        try:
            disks = scan_physical_disks()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            selector.set_options([])
            selector.clear()
            self.refresh_disk_controls()
            self.notify(f"Unable to scan disks: {error}", severity="error", timeout=8)
            return
        options = [(label, path) for label, path in disks]
        selector.set_options(options)
        available = {path for _, path in disks}
        if previous in available:
            selector.value = previous
        elif self.values.get("target_disk") in available:
            selector.value = self.values["target_disk"]
        else:
            selector.clear()
        self.refresh_disk_controls()

    def on_select_changed(self, event: Select.Changed) -> None:
        self.refresh_field_visibility()
        self.refresh_disk_controls()

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        self.refresh_field_visibility()

    def refresh_disk_controls(self) -> None:
        if self.index != 1:
            return
        install_target = self.query_one("#field-install_target", Select).value
        target_disk = self.query_one("#field-target_disk", Select).value
        disk_mode = install_target == "disk"
        disk_selected = isinstance(target_disk, str) and bool(target_disk)
        self.query_one("#partition-editor", Button).disabled = not (disk_mode and disk_selected)
        self.query_one("#next", Button).disabled = disk_mode and not disk_selected

    def refresh_field_visibility(self) -> None:
        values = self.collect()
        for field in self.definition["fields"]:
            row = self.query_one(f"#field-row-{field['id']}", Vertical)
            row.display = field_is_visible(field, values)
        self.refresh_disk_controls()

    def collect(self) -> dict[str, Any]:
        result = dict(self.values)
        for field in self.definition["fields"]:
            key, kind = field["id"], field["kind"]
            widget_id = f"field-{key}"
            if kind in ("select", "disk_select"):
                selected = self.query_one(f"#{widget_id}", Select).value
                result[key] = "" if selected is Select.BLANK else selected
            elif kind == "checkbox":
                result[key] = self.query_one(f"#{widget_id}", Checkbox).value
            elif kind == "textarea":
                result[key] = self.query_one(f"#{widget_id}", TextArea).text
            elif kind == "multi":
                result[key] = [choice for _, choice in field["choices"] if self.query_one(f"#{widget_id}-{choice}", Checkbox).value]
            else:
                result[key] = self.query_one(f"#{widget_id}", Input).value.strip()
        return result

    def storage_editor_result(self, result: list[dict[str, str]] | None) -> None:
        if result is not None:
            self.values["storage_layout"] = result

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "refresh-disks":
            self.scan_target_disks()
        elif event.button.id == "partition-editor":
            if self.collect().get("install_target") != "disk":
                return
            current = self.collect()
            self.app.push_screen(
                StorageEditorScreen(self.values.get("storage_layout", []), current.get("target_disk", "")),
                callback=self.storage_editor_result,
            )
        elif event.button.id == "back":
            self.dismiss({"_navigation": "back"})
        elif event.button.id == "next":
            try:
                values = self.collect()
                if self.index == 6:
                    downloads = int(values["parallel_downloads"])
                    if not 1 <= downloads <= 20:
                        raise ValueError("Parallel downloads must be between 1 and 20.")
                self.dismiss(values)
            except (ValueError, TypeError) as error:
                self.notify(str(error), severity="error")


class ReviewScreen(WizardScreen):
    CSS = """
    ReviewScreen #review-shell { height: 1fr; padding: 1 3; }
    #review-content { height: 1fr; border: round $primary; padding: 1 2; }
    #review-actions { height: auto; margin-top: 1; }
    #review-actions Button { min-width: 16; }
    .muted { color: $text-muted; }
    """
    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True), ("escape", "go_back", "Back")]
    def __init__(self, values: dict[str, Any]):
        super().__init__()
        self.values = values

    def compose(self) -> ComposeResult:
        export = build_export(self.values)
        summary = yaml.safe_dump(export, sort_keys=False, allow_unicode=True)
        yield Header(show_clock=False)
        with Vertical(id="review-shell"):
            yield Static(f"Step {len(PAGES) + 2} of {len(PAGES) + 2}  ·  Review & export")
            yield Static("Review your configuration", id="page-heading")
            yield Static("Nothing has been installed, mounted, formatted, or changed. Export creates a YAML file only.", classes="muted")
            with VerticalScroll(id="review-content"):
                yield Static(summary)
            yield Label("Export path")
            yield Input(value="dnfstrap.yaml", id="export-path")
            with Horizontal(id="review-actions"):
                yield Button("Back", id="back")
                yield Button("Export YAML", id="export", variant="primary")
                yield Button("Begin installation", id="install", disabled=True)
        yield Footer()

    def action_go_back(self) -> None:
        self.dismiss({"_navigation": "back"})

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "back":
            self.dismiss({"_navigation": "back"})
        elif event.button.id == "install":
            self.notify("The installation backend is intentionally not implemented.", severity="warning")
        elif event.button.id == "export":
            path = Path(self.query_one("#export-path", Input).value).expanduser()
            try:
                if not path.name:
                    raise ValueError("Choose a valid file path.")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(yaml.safe_dump(build_export(self.values), sort_keys=False, allow_unicode=True), encoding="utf-8")
                self.notify(f"Configuration exported to {path}", severity="information", timeout=8)
            except (OSError, ValueError) as error:
                self.notify(str(error), severity="error")


class DnfstrapApp(App[None]):
    BINDINGS = [Binding("ctrl+g", "request_exit", "Quit", show=True, priority=True)]
    TITLE = "dnfstrap"
    SUB_TITLE = "Fedora configuration wizard"
    CSS = """
    Screen { background: $background; }
    Button.-primary { background: $primary; }
    """
    def __init__(self):
        super().__init__()
        self.values = default_state()
        self.page_index = 0

    def on_mount(self) -> None:
        self.push_screen(WelcomeScreen(), callback=self.welcome_result)

    def action_request_exit(self) -> None:
        self.push_screen(ConfirmExitScreen(), callback=self.exit_confirmation_result)

    def exit_confirmation_result(self, confirmed: bool | None) -> None:
        if confirmed:
            self.exit()

    def welcome_result(self, result: Any) -> None:
        if result == "continue":
            self.open_page(0)

    def open_page(self, index: int) -> None:
        self.page_index = index
        self.push_screen(WizardPage(index, self.values), callback=self.page_result)

    def page_result(self, result: Any) -> None:
        if result is None:
            return
        if isinstance(result, dict) and result.get("_navigation") == "back":
            if self.page_index == 0:
                self.push_screen(WelcomeScreen(), callback=self.welcome_result)
            else:
                self.open_page(self.page_index - 1)
            return
        self.values.update(result)
        if self.page_index + 1 < len(PAGES):
            self.open_page(self.page_index + 1)
        else:
            self.push_screen(ReviewScreen(self.values), callback=self.review_result)

    def review_result(self, result: Any) -> None:
        if isinstance(result, dict) and result.get("_navigation") == "back":
            self.open_page(len(PAGES) - 1)


def launch() -> None:
    """Start the interactive configuration wizard."""
    DnfstrapApp().run()


def main() -> int:
    """Backward-compatible entry point for previously installed console scripts."""
    from .cli import main as cli_main

    return cli_main()
