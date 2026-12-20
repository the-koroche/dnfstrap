# Archinstall UI parity audit

This document records the current UI mapping against the upstream Archinstall Textual interface. It is a behavior and feature audit, not a claim of pixel-perfect compatibility. dnfstrap is an independent Fedora-focused implementation and does not import Archinstall code.

## Main menu

| Archinstall section | dnfstrap section | Current coverage |
| --- | --- | --- |
| Archinstall language | Installer language | English/Russian selection; UI translation is not dynamically applied yet |
| Locales | Locales | Locale, encoding, keyboard layout, console font |
| Mirrors and repositories | Mirrors and repositories | Fedora third-party repos, testing toggle, custom mirrors/repos, GPG policy; no live region/mirror ranking |
| Disk configuration | Disk configuration | Guided/manual/pre-mounted, partition editor, LUKS2/LVM/Snapper preferences |
| Swap | Swap | zram, partition, swap file, size, algorithm, priority |
| Bootloader | Bootloader | GRUB2/systemd-boot, UEFI/BIOS, UKI, removable path, Plymouth, Secure Boot preference |
| Kernels | Kernels | Multi-select Fedora kernel packages |
| Additional firmware | Additional firmware | Optional package selection and custom package list |
| Hostname | Hostname | Hostname editor |
| Authentication | Authentication | Root-account policy, user list, sudo/wheel, SSH keys; no per-user password wizard or U2F |
| Profile | Profile | Base profile, desktop, graphics-driver policy, greeter |
| Applications | Applications | Bluetooth, audio, CUPS, power management, firewall, SSH, virtualization, fonts |
| Network configuration | Network configuration | NetworkManager/systemd-networkd, DHCP/manual IPv4, DNS, optional SSID; no live Wi-Fi scan |
| Pacman | DNF | Parallel downloads, mirror/cache/weak-dependency behavior, color and metadata preferences |
| Additional packages | Additional packages | RPM package list |
| Timezone | Timezone | Region/City input; searchable zone database picker remains to be implemented |
| Automatic time sync (NTP) | Automatic time sync (NTP) | Enable/disable |
| Save configuration | Save configuration | YAML export |
| Install | Install | Deliberately remains a non-executing placeholder |
| Abort | Abort | Exit |

## Disk submenu

Implemented as a separate nested screen hierarchy:
- Partitioning mode: guided, manual, or existing mountpoint.
- Disk selection and return-to-disk-selection action.
- Partition list with add, edit, delete, format toggle, bootable/ESP flags, Btrfs compression/nodatacow flags, and subvolume text.
- Suggested EFI + root layout and removal of newly proposed partitions.
- LVM, LUKS2, and Btrfs snapshot preferences.
- Read-only disk discovery and configuration-only behavior.

Remaining differences from Archinstall:
- No exact partition start/end sector geometry or true interleaved free-space segments.
- No complete multi-disk layout editor or partition-type/sector-alignment editor.
- LVM volume-group/logical-volume editor is not complete.
- LUKS2 password, iteration-time, encrypted-device selection, and hardware-token flows are not implemented.
- Btrfs subvolume data is captured as text but not yet normalized into a validated subvolume model.
- Guided layout presets are currently intentionally small.

## Interaction model

Implemented:
- Main menu with contextual detail and current-value preview.
- Dedicated nested section menus.
- Per-setting editor screens.
- Multi-select lists with Space/Enter toggling.
- Escape-to-back behavior for modal screens.
- Save, reset-section, and cancel actions.
- Configuration-only disk discovery and YAML output.

Still to implement for closer parity:
- Dynamic translation after changing installer language.
- Consistent reset/skip semantics on every individual menu item.
- Search/filterable large lists (timezones, keyboard maps, package catalogues).
- More complete per-section validation and dependency disabling.
- Dedicated user-account creation/edit/delete wizard and secure local credential prompts.
- Live hardware capability detection and conditional option availability.
- Full install review screen with explicit validation errors and a future executor.

## Safety boundary

No screen in the current revision partitions, formats, mounts, encrypts, or installs software. All disk operations remain proposed configuration data. The Install action is not an installer backend.
