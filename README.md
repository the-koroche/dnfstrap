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

Selecting a menu entry opens a dedicated nested menu. Each option can be highlighted, previewed, edited, reset to its default, and saved independently. Section menus now cover keyboard layout and locale encoding, Fedora third-party repositories, zram and swap options, bootloader settings, kernel and firmware package selection, root/user account settings, desktop profiles, graphics and greeter preferences, common system applications, NetworkManager/manual network settings, DNF behavior, package lists, timezone, and NTP.

The disk submenu supports target selection, guided/manual/pre-mounted modes, partition tables, filesystem and mountpoint editing, formatting and boot/ESP flags, Btrfs compression/nodatacow/subvolume fields, LUKS2/LVM preferences, and a proposed-layout helper. The manual editor still uses an approximate free-space model rather than Archinstall's full start/end sector geometry.

Keyboard navigation uses the arrow keys and Enter; Escape backs out of the active modal, and Space toggles entries in multi-select lists. The main menu displays contextual descriptions and configuration previews. This is an independent Textual implementation inspired by Archinstall's interaction model, not a pixel-perfect port.

## Configuration and safety boundary

The current application is still configuration-only:

- Disk discovery uses read-only `lsblk`.
- Partition plans are validated and serialized, but never applied.
- No partitioning, formatting, encryption, mounting, package installation, account creation, or bootloader installation is performed.
- The Install menu entry is a placeholder until the Fedora installation backend exists.
- Authentication follows Archinstall's root-password, user-account manager, and U2F setup structure. Usernames are validated; accounts can be added, removed, and promoted/demoted for sudo.
- Passwords are held in memory during the session and, when saving, written only to a separate authenticated encrypted credentials vault. The YAML stores vault key references, never plaintext passwords. A vault passphrase is requested at save time and is not retained.
- U2F/FIDO2 options are configuration preferences only in this revision: hardware discovery and PAM integration are not performed.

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
