# dnfstrap

A configuration-first TUI for planning a minimal Fedora installation.

The current MVP is deliberately **non-invasive**. It discovers disks using read-only `lsblk`, collects installation choices in a Textual interface, and writes a YAML configuration. It does not partition, format, encrypt, mount, install packages, create users, or change system settings.

## Current scope

- Python TUI built with [Textual](https://textual.textualize.io/)
- General settings: profile, hostname, timezone, locale
- Storage configuration:
  - Read-only disk discovery and stable identity hints (WWN/serial)
  - Guided or manual partition layout
  - GPT or MBR partition table
  - Btrfs, ext4, or XFS root filesystem
  - Swap partition, swap file, or no swap
  - Optional LUKS2 and LVM selections
- Boot configuration: UEFI/BIOS, GRUB/systemd-boot, Secure Boot preference
- User configuration: primary account, full name, supplementary groups, root-account policy
- Packages and audio provider (PipeWire, PulseAudio, or none)
- YAML preview and export to `dnfstrap.yaml`

## Password handling

Passwords are **never written to the YAML file**. The configuration records a `source: prompt` instruction for the future installer, which must request secrets interactively or through another secure secret channel.

## Requirements

- Python 3.10+
- Textual
- PyYAML
- `lsblk` (util-linux) for disk discovery; without it, disk selection remains empty

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
dnfstrap
```

Alternatively:

```bash
python -m dnfstrap
```

## Safety boundary

This version only describes the desired installation. Disk discovery is read-only. There is no installer or system executor yet. Never treat a generated disk path alone as sufficient authorization for destructive operations: a future installer must revalidate device identity and require explicit confirmation immediately before changing storage.

## License

MIT
