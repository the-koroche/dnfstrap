# dnfstrap

A Fedora configuration wizard built with Python and Textual.

dnfstrap currently provides a guided, Ubiquity-style sequence for defining a Fedora installation plan. This branch is a UX and configuration prototype: it does not install Fedora or modify the running system.

## Wizard

1. Welcome
2. Installer language
3. Disk configuration
4. Users & authentication
5. Time & locale
6. Network configuration
7. System components
8. DNF configuration
9. Review & YAML export

The wizard keeps installer language separate from the target system locale. The disk page describes a proposed target, partitioning mode, filesystem, LUKS, LVM, swap, and mountpoints; it does not probe or write to block devices. User/password controls are configuration preferences only; this prototype deliberately does not collect passwords. Network settings, audio, Bluetooth, CUPS, firmware, DNF defaults, third-party repositories, and COPR selections are stored in the exported configuration.

## Safety boundary

- No partitioning, formatting, encryption, mounting, account creation, network changes, package installation, or bootloader installation is performed.
- No disk discovery is performed.
- The final installation button is intentionally disabled.
- Export writes a YAML configuration file only. It contains no passwords or other credential material.
- The exported schema is a UX prototype and is not yet a stable installer/backend contract.

## Localization

Locale files live in `locales/<locale>/messages.json`. English is currently the only available interface language; the directory and message-key structure are ready for additional translations.

## Requirements

- Python 3.10+
- Textual
- PyYAML

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
dnfstrap
```

## License

MIT
