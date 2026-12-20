"""dnfstrap Textual application entry point."""
from .tui_app import DnfstrapApp, discover_disks, main, parse_manual_partitions

__all__ = ["DnfstrapApp", "discover_disks", "parse_manual_partitions", "main"]

if __name__ == "__main__":
    main()
