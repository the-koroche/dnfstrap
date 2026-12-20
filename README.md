# dnfstrap

A configuration-first TUI for planning Fedora installations.

The TUI currently builds a declarative installation configuration. Disk discovery uses read-only `lsblk`; the application does not partition, format, encrypt, mount, install packages, create users, or alter the host.

## Configuration UI

- General: profile, hostname, timezone, locale
- Storage: guided, manual, or pre-mounted mode; target disk; GPT/MBR; EFI/root/home/swap layouts; Btrfs/ext4/XFS; Btrfs compression and Snapper preference; swap; LUKS2; LVM
- Manual partition builder: enter mountpoint, size, and filesystem, then add each row to the editable partition text area; supported sizes are GiB, MiB, or `rest`
- Users: primary account, groups, optional root account, masked password inputs and confirmation
- Boot: UEFI/BIOS, GRUB/systemd-boot, Secure Boot preference
- Packages and audio provider
- Live YAML preview

## Passwords and credentials

Ordinary `dnfstrap.yaml` contains references to secrets, never their values. If passwords are entered in the TUI, they are saved separately in `dnfstrap.credentials.enc`. The credentials file is encrypted using a key derived from a separate passphrase with scrypt and Fernet authenticated encryption; it is created with owner-only permissions. If no password is supplied, the configuration tells the future installer to prompt interactively.

This follows Archinstall's separation of configuration and credentials files, but uses an encrypted vault for all entered secrets. The future installer must decrypt the vault interactively and hash account passwords using the target system's supported password-hashing mechanism before creating accounts. The LUKS passphrase must remain recoverable by the installer, so it is stored only inside the encrypted vault.

Keep the credentials-file passphrase separately and safely. Losing it makes the encrypted credentials unrecoverable. Do not commit either generated file to version control.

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

This version is a configuration editor, not an installer. A selected disk is only recorded in YAML; no storage operations are executed. Before a future executor changes storage, it must revalidate device identity (prefer WWN/serial), detect mounted/in-use devices, show the complete proposed partition plan, and require explicit confirmation immediately before destructive operations. Non-interactive execution must require explicit destructive-operation consent.

## License

MIT
