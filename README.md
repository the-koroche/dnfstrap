# dnfstrap

A Fedora system configuration wizard built with Python and Textual.

dnfstrap provides a guided workflow for defining a Fedora installation plan. This branch contains a configuration and user-interface prototype only; it does not install Fedora or modify the running system.

## Configuration workflow

1. Welcome
2. Installer language
3. Disk configuration
4. Users & authentication
5. Time & locale
6. Network configuration
7. System components
8. DNF configuration
9. Review & YAML export

The installer interface language is independent of the target system locale. Storage options describe a proposed target, partitioning mode, filesystem, encryption, volume management, swap, and mountpoints; the prototype does not probe or write to block devices. Account settings are declarative preferences and no passwords are collected. Network, audio, Bluetooth, printing, firmware, package-manager defaults, and repository selections are included in the exported configuration.

## Safety boundary

- No partitioning, formatting, encryption, mounting, account creation, network changes, package installation, or bootloader installation is performed.
- Physical disk discovery uses read-only system queries; no block-device changes are made.
- The final installation action is intentionally unavailable.
- Export writes a YAML configuration file only. It contains no passwords or other credential material.
- The exported schema is a UX prototype and is not yet a stable installer/backend contract.

## Localization

Locale files live in `src/dnfstrap/locales/<locale>/messages.json`. English is currently the only available interface language; the directory and message-key structure are ready for additional translations.

## Host checks

Before opening the TUI, dnfstrap reads `/etc/os-release` and verifies that the host is Fedora or a RHEL-compatible distribution. It also checks that the `dnf` executable is available in `PATH` and that `dnf --version` runs successfully. These checks are read-only and do not require root privileges. Unsupported systems or missing/broken DNF installations are reported before the wizard starts.

## Requirements

- Fedora or a RHEL-compatible distribution
- A working `dnf` executable in `PATH`
- Python 3.10+
- Textual
- PyYAML

## Command-line interface

Running `dnfstrap` without a subcommand opens the interactive wizard. The initial CLI includes:

- `dnfstrap --help` — show general usage and available commands.
- `dnfstrap check` — check the host OS and DNF installation without opening the TUI.
- `dnfstrap config` — reserved configuration command (not implemented yet).
- `dnfstrap install` — reserved installation command (not implemented yet).
- `dnfstrap --version` — show the application version.

Use `--debug` to enable DEBUG logs, including the full argument list of every external command invoked by dnfstrap. INFO and DEBUG messages go to stdout; WARNING and ERROR messages go to stderr. Add `--log-file PATH` to also save the complete log to a file.

Examples:

```bash
dnfstrap --debug
dnfstrap --debug --log-file ./dnfstrap.log
dnfstrap check
```

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
dnfstrap
```

## License

MIT
