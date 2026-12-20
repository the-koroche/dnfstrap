# dnfstrap

A Fedora system installer project with an Archinstall-inspired Textual interface.

The TUI follows the same broad interaction model as Archinstall: a central configuration menu, highlighted-item descriptions and previews, modal submenus, keyboard navigation, and a final configuration review. It is an independent implementation using Textual; it does not import Archinstall code.

## Interface

The main menu contains:

- Installer language and system locales
- Mirrors and repositories
- Disk configuration
- Swap
- Bootloader
- Kernels and additional firmware
- Hostname and authentication
- System profile and applications
- Network configuration
- DNF settings and additional packages
- Timezone and NTP
- Save configuration, Install, and Abort

Selecting a menu entry opens a dedicated submenu. The disk submenu supports target selection, guided/manual modes, partition table and filesystem choices, Btrfs options, LUKS2/LVM preferences, and a textual partition plan. The main menu displays a contextual description and a summary of the selected item's current values.

## Configuration and safety boundary

The current application is still configuration-only:

- Disk discovery uses read-only `lsblk`.
- Partition plans are validated and serialized, but never applied.
- No partitioning, formatting, encryption, mounting, package installation, user creation, or bootloader installation is performed.
- The Install menu entry is a placeholder until the Fedora installation backend exists.
- Passwords are represented as prompt references; this UI revision does not write plaintext passwords or create a credentials vault.

Before an eventual executor changes storage, it must revalidate device identity (prefer WWN/serial), detect mounted/in-use devices, show the complete proposed partition plan, and require explicit confirmation immediately before destructive operations. Non-interactive execution must require explicit destructive-operation consent.

Secure Boot and Snapper selections are currently configuration preferences, not guarantees that the installed system will have a working Secure Boot chain or snapshot setup.

## Requirements

- Python 3.10+
- Textual
- PyYAML
- cryptography (used by the configuration/credentials helpers)
- `lsblk` (util-linux) for disk discovery

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
dnfstrap
```

## License

MIT
