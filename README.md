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
- No disk discovery is performed.
- The final installation action is intentionally unavailable.
- Export writes a YAML configuration file only. It contains no passwords or other credential material.
- The exported schema is a UX prototype and is not yet a stable installer/backend contract.

## Localization

Locale files live in `src/dnfstrap/locales/<locale>/messages.json`. English is currently the only available interface language; the directory and message-key structure are ready for additional translations.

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
