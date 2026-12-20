# dnfstrap

A configuration-first TUI for planning Fedora installations.

The TUI builds a declarative YAML installation configuration. Disk discovery uses read-only `lsblk`; the application does not partition, format, encrypt, mount, install packages, create users, or alter the host.

## Configuration tabs

- **Language**: installer UI language (English or Russian); does not directly set the installed system language.
- **Locales**: installed system locale. It follows the installer language until the user presses **Apply locale**, after which the two settings are independent.
- **Disk configuration**: guided or manual layouts, GPT/MBR, Btrfs/ext4/XFS, compression and snapshot preference, LUKS2, LVM, partition list editor, and a root-mountpoint source. Selecting a disk loads its currently discovered partitions into the editor as existing, unformatted-preservation entries.
- **Swap**: disabled, swap partition, or swap file.
- **Bootloader**: UEFI/BIOS, GRUB/systemd-boot, Secure Boot preference.
- **Hostname** and **Network configuration**.
- **Authentication**: multiple user accounts, supplementary groups, optional per-account passwords, and optional root account. Passwords are entered alongside their corresponding account or storage setting.
- **Packages**: DNF is the package manager and is enabled by default; optional network utilities, PipeWire/PulseAudio/none, CUPS, filesystem utilities, parted, disk utilities, and additional packages.
- **Time**: timezone and automatic time synchronization (NTP).
- **Review / YAML**: live configuration preview and file generation.

## Passwords and credentials

Ordinary `dnfstrap.yaml` contains references to secrets, never their values. If passwords are entered in the TUI, they are saved separately in `dnfstrap.credentials.enc`. The credentials file is encrypted using a key derived from a separate passphrase with scrypt and Fernet authenticated encryption; it is created with owner-only permissions. If no account password is supplied, the configuration asks the future installer to prompt interactively.

Keep the credentials-file passphrase separately and safely. Losing it makes the encrypted credentials unrecoverable. Do not commit generated configuration or credentials files to version control.

## Requirements

- Python 3.10+
- Textual
- PyYAML
- cryptography
- `lsblk` (util-linux) for disk discovery

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
dnfstrap
```

## Safety boundary

This version is a configuration editor, not an installer. A selected disk is only recorded in YAML; no storage operations are executed. Existing partitions are inspected read-only and loaded into the partition editor; changes are only proposed in the YAML. Before a future executor changes storage, it must revalidate device identity (prefer WWN/serial), detect mounted/in-use devices, show the complete proposed partition plan, and require explicit confirmation immediately before destructive operations. Non-interactive execution must require explicit destructive-operation consent.

The Secure Boot field is currently a preference only, not a claim that the generated installation has a verified Secure Boot chain.
 
## License

MIT
