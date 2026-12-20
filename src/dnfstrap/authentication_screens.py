"""Archinstall-style authentication and user-management screens.

Credentials remain in memory until the user explicitly saves an encrypted vault.
No account or PAM changes are made by this module.
"""
from __future__ import annotations

import re
from typing import Any

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Input, Label, ListItem, ListView, Static


def validate_username(username: str) -> str | None:
    if re.fullmatch(r"[a-z_][a-z0-9_-]*\$?", username) and len(username) <= 32:
        return None
    return "Invalid username. Use lowercase letters, digits, _ or -, starting with a letter or _."


def password_strength(password: str) -> str:
    """Small local indicator; this is guidance, not a password-security guarantee."""
    if not password:
        return "Not set"
    categories = sum((
        any(ch.islower() for ch in password),
        any(ch.isupper() for ch in password),
        any(ch.isdigit() for ch in password),
        any(not ch.isalnum() for ch in password),
    ))
    if len(password) >= 14 and categories >= 3:
        return "Strong"
    if len(password) >= 10 and categories >= 2:
        return "Moderate"
    return "Weak"


class PasswordEntryScreen(ModalScreen[str | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    PasswordEntryScreen { align: center middle; }
    #password-frame { width: 68%; height: auto; max-height: 85%; border: round $primary; background: $surface; padding: 1 2; }
    .hint { color: $text-muted; }
    """

    def __init__(self, title: str, minimum_length: int = 1):
        super().__init__()
        self.title_text = title
        self.minimum_length = minimum_length

    def compose(self) -> ComposeResult:
        with Vertical(id="password-frame"):
            yield Static(self.title_text)
            yield Static("Password", classes="hint")
            yield Input(password=True, id="password")
            yield Static("Confirm password", classes="hint")
            yield Input(password=True, id="confirm")
            yield Static("Strength: Not set", id="strength")
            yield Static("The value is kept in memory and is never written to the YAML file.", classes="hint")
            with Horizontal():
                yield Button("Save password", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "password":
            strength = password_strength(event.value)
            self.query_one("#strength", Static).update(f"Strength: {strength}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        password = self.query_one("#password", Input).value
        confirm = self.query_one("#confirm", Input).value
        if len(password) < self.minimum_length:
            self.notify(f"Password must contain at least {self.minimum_length} characters.", severity="error")
            return
        if password != confirm:
            self.notify("Passwords do not match.", severity="error")
            return
        self.dismiss(password)


class RootPasswordScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Back")]
    CSS = """
    RootPasswordScreen { align: center middle; }
    #root-frame { width: 62%; height: auto; border: round $primary; background: $surface; padding: 1 2; }
    """

    def __init__(self, enabled: bool, configured: bool):
        super().__init__()
        self.enabled = enabled
        self.configured = configured

    def compose(self) -> ComposeResult:
        with Vertical(id="root-frame"):
            yield Static("Root password")
            yield Static(
                f"Root account: {'enabled' if self.enabled else 'locked'}\n"
                f"Password: {'configured in this session' if self.configured else 'not configured'}"
            )
            yield Button("Set / change root password", id="set", variant="primary")
            yield Button("Disable root account", id="disable")
            yield Button("Back", id="back")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "disable":
            self.dismiss({"enabled": False, "password": None})
        elif event.button.id == "back":
            self.dismiss(None)
        elif event.button.id == "set":
            self.app.push_screen(
                PasswordEntryScreen("Enter root password"),
                callback=lambda value: self.dismiss({"enabled": True, "password": value}) if value else None,
            )


class UserEditorScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Cancel")]
    CSS = """
    UserEditorScreen { align: center middle; }
    #user-editor-frame { width: 72%; height: auto; border: round $primary; background: $surface; padding: 1 2; }
    """

    def __init__(self, user: dict[str, Any] | None = None):
        super().__init__()
        self.user = dict(user or {})

    def compose(self) -> ComposeResult:
        with Vertical(id="user-editor-frame"):
            yield Static("Add user" if not self.user else f"Edit user: {self.user.get('username', '')}")
            yield Static("Username (Linux account name)")
            yield Input(value=self.user.get("username", ""), id="username", disabled=bool(self.user))
            yield Static("Supplementary groups (comma-separated)")
            yield Input(value=",".join(self.user.get("groups", [])), id="groups")
            yield Checkbox("Superuser (sudo / wheel)", value=bool(self.user.get("sudo", True)), id="sudo")
            with Horizontal():
                yield Button("Continue", id="continue", variant="primary")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
            return
        username = self.query_one("#username", Input).value.strip()
        error = validate_username(username)
        if error:
            self.notify(error, severity="error")
            return
        groups = [part.strip() for part in self.query_one("#groups", Input).value.split(",") if part.strip()]
        is_sudo = self.query_one("#sudo", Checkbox).value
        if is_sudo and "wheel" not in groups:
            groups.append("wheel")
        if not is_sudo:
            groups = [group for group in groups if group != "wheel"]
        self.dismiss({"username": username, "groups": groups, "sudo": is_sudo})


class UserManagementScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Back")]
    CSS = """
    UserManagementScreen { align: center middle; }
    #users-frame { width: 82%; height: 82%; border: round $primary; background: $surface; padding: 1 2; }
    #users-list { height: 1fr; border: round $primary; }
    """

    def __init__(self, users: list[dict[str, Any]], credentials: dict[str, str]):
        super().__init__()
        self.users = [dict(user) for user in users]
        self.credentials = dict(credentials)

    def compose(self) -> ComposeResult:
        with Vertical(id="users-frame"):
            yield Static("User accounts")
            yield Static("Select an account, then choose an action.")
            yield ListView(*(ListItem(Label("")) for _ in self.users), id="users-list")
            with Horizontal():
                yield Button("Add user", id="add", variant="primary")
                yield Button("Change password", id="password")
                yield Button("Promote / demote sudo", id="sudo")
                yield Button("Delete user", id="delete", variant="error")
            with Horizontal():
                yield Button("Done", id="done", variant="primary")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self.refresh_users()
        if self.users:
            self.query_one("#users-list", ListView).index = 0

    def refresh_users(self) -> None:
        listing = self.query_one("#users-list", ListView)
        for index, user in enumerate(self.users):
            status = "sudo" if user.get("sudo") else "regular"
            groups = ", ".join(user.get("groups", [])) or "no extra groups"
            listing.children[index].query_one(Label).update(f"{user['username']}  [{status}]  ({groups})")

    def selected_user(self) -> dict[str, Any] | None:
        listing = self.query_one("#users-list", ListView)
        index = listing.index
        return self.users[index] if index is not None and 0 <= index < len(self.users) else None

    def on_button_pressed(self, event: Button.Pressed) -> None:
        action = event.button.id
        if action in {"cancel", "done"}:
            if action == "cancel":
                self.dismiss(None)
            else:
                self.dismiss({"users": self.users, "credentials": self.credentials})
            return
        if action == "add":
            self.app.push_screen(UserEditorScreen(), callback=self.add_user_details)
            return
        user = self.selected_user()
        if user is None:
            self.notify("Select a user first.", severity="warning")
            return
        username = user["username"]
        key = f"user:{username}"
        if action == "password":
            self.app.push_screen(
                PasswordEntryScreen(f"Enter a new password for {username}"),
                callback=lambda value, selected_key=key: self.credentials.__setitem__(selected_key, value) if value else None,
            )
        elif action == "sudo":
            user["sudo"] = not bool(user.get("sudo"))
            groups = list(user.get("groups", []))
            if user["sudo"] and "wheel" not in groups:
                groups.append("wheel")
            if not user["sudo"]:
                groups = [group for group in groups if group != "wheel"]
            user["groups"] = groups
            self.refresh_users()
        elif action == "delete":
            self.users = [entry for entry in self.users if entry["username"] != username]
            self.credentials.pop(key, None)
            self.query_one("#users-list", ListView).clear()
            self.refresh_users()

    def add_user_details(self, details: dict[str, Any] | None) -> None:
        if details is None:
            return
        username = details["username"]
        if any(user["username"] == username for user in self.users):
            self.notify("A user with this username already exists.", severity="error")
            return
        self.app.push_screen(
            PasswordEntryScreen(f"Enter a password for {username}"),
            callback=lambda value, selected=details: self.add_user_with_password(selected, value),
        )

    def add_user_with_password(self, details: dict[str, Any], password: str | None) -> None:
        if not password:
            return
        self.users.append(details)
        self.credentials[f"user:{details['username']}"] = password
        listing = self.query_one("#users-list", ListView)
        listing.append(ListItem(Label("")))
        self.refresh_users()
        listing.index = len(self.users) - 1


class U2FSetupScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Back")]
    CSS = """
    U2FSetupScreen { align: center middle; }
    #u2f-frame { width: 72%; height: auto; border: round $primary; background: $surface; padding: 1 2; }
    """

    def __init__(self, config: dict[str, Any] | None):
        super().__init__()
        self.config = dict(config or {})

    def compose(self) -> ComposeResult:
        with Vertical(id="u2f-frame"):
            yield Static("U2F / FIDO2 login setup")
            yield Static("The current configuration-only build does not scan hardware keys or modify PAM.")
            yield Checkbox("Enable U2F login preference", value=bool(self.config.get("enabled", False)), id="enabled")
            yield Checkbox("Passwordless login", value=self.config.get("method", "second_factor") == "passwordless", id="passwordless")
            yield Checkbox("Passwordless sudo", value=bool(self.config.get("passwordless_sudo", False)), id="passwordless-sudo")
            with Horizontal():
                yield Button("Save", id="save", variant="primary")
                yield Button("Disable", id="disable")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "disable":
            self.dismiss({"enabled": False, "method": "second_factor", "passwordless_sudo": False})
        elif event.button.id == "save":
            enabled = self.query_one("#enabled", Checkbox).value
            passwordless = self.query_one("#passwordless", Checkbox).value
            passwordless_sudo = self.query_one("#passwordless-sudo", Checkbox).value
            self.dismiss({
                "enabled": enabled,
                "method": "passwordless" if passwordless else "second_factor",
                "passwordless_sudo": passwordless_sudo if enabled else False,
            })


class AuthenticationMenuScreen(ModalScreen[dict[str, Any] | None]):
    BINDINGS = [("escape", "cancel", "Back")]
    CSS = """
    AuthenticationMenuScreen { align: center middle; }
    #auth-frame { width: 78%; height: 78%; border: round $primary; background: $surface; padding: 1 2; }
    #auth-list { height: 1fr; border: round $primary; }
    """

    def __init__(self, values: dict[str, Any], credentials: dict[str, str]):
        super().__init__()
        self.root_enabled = bool(values.get("root_enabled", False))
        self.users = self._normalize_users(values.get("users", values.get("0", [])))
        self.u2f = dict(values.get("u2f", {}))
        self.credentials = dict(credentials)

    @staticmethod
    def _normalize_users(raw: Any) -> list[dict[str, Any]]:
        if isinstance(raw, list):
            return [dict(user) for user in raw if isinstance(user, dict) and user.get("username")]
        users = []
        if isinstance(raw, str):
            for line in raw.splitlines():
                parts = [part.strip() for part in line.split("|")]
                if parts and parts[0] and validate_username(parts[0]) is None:
                    sudo = len(parts) < 3 or "wheel" in [group.strip() for group in parts[2].split(",")]
                    groups = [group.strip() for group in parts[2].split(",") if group.strip()] if len(parts) > 2 else ["wheel"]
                    users.append({"username": parts[0], "groups": groups, "sudo": sudo})
        return users

    def compose(self) -> ComposeResult:
        with Vertical(id="auth-frame"):
            yield Static("Authentication")
            yield Static("Configure root access, regular users and optional U2F login.")
            yield ListView(
                ListItem(Label("Root password")),
                ListItem(Label("User account")),
                ListItem(Label("U2F login setup")),
                id="auth-list",
            )
            yield Static("", id="auth-preview")
            with Horizontal():
                yield Button("Save", id="save", variant="primary")
                yield Button("Reset", id="reset")
                yield Button("Cancel", id="cancel")

    def action_cancel(self) -> None:
        self.dismiss(None)

    def on_mount(self) -> None:
        self.query_one("#auth-list", ListView).index = 0
        self.update_preview()

    def update_preview(self) -> None:
        preview = (
            f"Root account: {'enabled' if self.root_enabled else 'locked'}\n"
            f"Regular users: {len(self.users)}\n"
            f"Users with sudo: {sum(bool(user.get('sudo')) for user in self.users)}\n"
            f"U2F: {'configured' if self.u2f.get('enabled') else 'disabled'}"
        )
        self.query_one("#auth-preview", Static).update(preview)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "auth-list" or event.list_view.index is None:
            return
        index = event.list_view.index
        if index == 0:
            self.app.push_screen(
                RootPasswordScreen(self.root_enabled, "root_password" in self.credentials),
                callback=self.root_result,
            )
        elif index == 1:
            self.app.push_screen(
                UserManagementScreen(self.users, self.credentials),
                callback=self.users_result,
            )
        elif index == 2:
            self.app.push_screen(U2FSetupScreen(self.u2f), callback=self.u2f_result)

    def root_result(self, result: dict[str, Any] | None) -> None:
        if result is None:
            return
        self.root_enabled = result["enabled"]
        if result.get("password"):
            self.credentials["root_password"] = result["password"]
        elif not self.root_enabled:
            self.credentials.pop("root_password", None)
        self.update_preview()

    def users_result(self, result: dict[str, Any] | None) -> None:
        if result is None:
            return
        self.users = result["users"]
        self.credentials = result["credentials"]
        self.update_preview()

    def u2f_result(self, result: dict[str, Any] | None) -> None:
        if result is not None:
            self.u2f = result
            self.update_preview()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "reset":
            self.root_enabled = False
            self.users = []
            self.u2f = {}
            self.credentials = {}
            self.update_preview()
        elif event.button.id == "save":
            if not self.root_enabled and not any(user.get("sudo") for user in self.users):
                self.notify("Set a root password or create at least one sudo user.", severity="error")
                return
            self.dismiss({
                "settings": {
                    "root_enabled": self.root_enabled,
                    "users": self.users,
                    "u2f": self.u2f,
                },
                "credentials": self.credentials,
            })
