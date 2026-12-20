# dnfstrap

A configuration-first TUI for planning a minimal Fedora setup.

The current MVP is intentionally **non-invasive**: it collects choices in a tabbed interface and writes a YAML configuration file. It does not install packages, change system settings, invoke shell commands, or modify services.

## Current scope

- Python TUI built with [Textual](https://textual.textualize.io/)
- Archinstall-inspired tabs:
  - **General** — profile, hostname, timezone, locale
  - **Packages** — additional package names
  - **Audio** — PipeWire, PulseAudio, or no audio configuration
  - **Review / YAML** — inspect the resulting configuration
- YAML output to `dnfstrap.yaml`
- Default profile: `tty-minimal`

## Requirements

- Python 3.10+
- Textual
- PyYAML

## Run from source

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
dnfstrap
```

Alternatively:

```bash
python -m dnfstrap.app
```

## Safety boundary

This version only generates a configuration document. There is no installer or system executor yet. The TUI and future execution layer are intended to remain separate: the UI describes the desired setup, while a later component can consume the YAML.

## License

MIT
