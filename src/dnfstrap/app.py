"""Textual interface for creating a dnfstrap YAML configuration."""

from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)

from .config import build_config, dump_config, write_config


class DnfstrapApp(App[None]):
    TITLE = "dnfstrap"
    SUB_TITLE = "Configuration editor"

    CSS = """
    Screen {
        background: $surface;
    }

    .page {
        padding: 1 2;
        height: 1fr;
    }

    .field-label {
        margin-top: 1;
        color: $text-muted;
    }

    Input, Select, TextArea {
        margin-bottom: 1;
    }

    #packages {
        height: 1fr;
        min-height: 8;
    }

    #preview {
        height: 1fr;
        border: round $primary;
        padding: 1;
        overflow: auto;
    }

    .actions {
        height: auto;
        padding: 1 2;
        background: $panel;
    }

    .hint {
        color: $text-muted;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        ("ctrl+g", "generate", "Generate YAML"),
        ("ctrl+q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="general"):
            with TabPane("General", id="general"):
                with Vertical(classes="page"):
                    yield Label("Installation profile", classes="field-label")
                    yield Select(
                        [("TTY minimal (default)", "tty-minimal")],
                        value="tty-minimal",
                        allow_blank=False,
                        id="profile",
                    )
                    yield Label("Hostname", classes="field-label")
                    yield Input(value="fedora", placeholder="fedora", id="hostname")
                    yield Label("Timezone", classes="field-label")
                    yield Input(value="UTC", placeholder="Europe/Nicosia", id="timezone")
                    yield Label("Locale", classes="field-label")
                    yield Input(value="en_US.UTF-8", placeholder="en_US.UTF-8", id="locale")
                    yield Static(
                        "This stage only collects settings. It does not modify the host system.",
                        classes="hint",
                    )
            with TabPane("Packages", id="packages-tab"):
                with Vertical(classes="page"):
                    yield Label("Additional packages", classes="field-label")
                    yield Static(
                        "Enter one package name per line. This list is stored in YAML only.",
                        classes="hint",
                    )
                    yield TextArea(
                        "vim\ngit\ncurl\n",
                        language=None,
                        show_line_numbers=True,
                        id="packages",
                    )
            with TabPane("Audio", id="audio-tab"):
                with Vertical(classes="page"):
                    yield Label("Audio provider", classes="field-label")
                    yield Select(
                        [
                            ("PipeWire (recommended)", "pipewire"),
                            ("PulseAudio", "pulseaudio"),
                            ("Do not configure audio", "none"),
                        ],
                        value="pipewire",
                        allow_blank=False,
                        id="audio",
                    )
                    yield Static(
                        "This is a configuration choice only. No audio packages or services are touched.",
                        classes="hint",
                    )
            with TabPane("Review / YAML", id="review"):
                with Vertical(classes="page"):
                    yield Static(
                        "Review the generated configuration. Use Ctrl+G or the button below to refresh it.",
                        classes="hint",
                    )
                    yield Static("", id="preview")
        with Horizontal(classes="actions"):
            yield Button("Refresh preview", id="refresh", variant="default")
            yield Button("Generate dnfstrap.yaml", id="generate", variant="primary")
            yield Button("Quit", id="quit")
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_preview()

    def on_input_changed(self, event: Input.Changed) -> None:
        self.refresh_preview()

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        self.refresh_preview()

    def on_select_changed(self, event: Select.Changed) -> None:
        self.refresh_preview()

    def collect_config(self) -> dict:
        profile = self.query_one("#profile", Select).value
        audio = self.query_one("#audio", Select).value
        package_text = self.query_one("#packages", TextArea).text
        packages = [
            line.strip()
            for line in package_text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        return build_config(
            profile=str(profile),
            hostname=self.query_one("#hostname", Input).value,
            timezone=self.query_one("#timezone", Input).value,
            locale=self.query_one("#locale", Input).value,
            packages=packages,
            audio=str(audio),
        )

    def refresh_preview(self) -> None:
        self.query_one("#preview", Static).update(dump_config(self.collect_config()))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "refresh":
            self.refresh_preview()
        elif event.button.id == "generate":
            self.action_generate()
        elif event.button.id == "quit":
            self.exit()

    def action_generate(self) -> None:
        self.refresh_preview()
        output = Path.cwd() / "dnfstrap.yaml"
        write_config(self.collect_config(), output)
        self.notify(f"Configuration written to {output}", title="YAML generated")


def main() -> None:
    DnfstrapApp().run()


if __name__ == "__main__":
    main()
