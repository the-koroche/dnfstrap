"""dnfstrap application entry point."""
from .wizard import DnfstrapApp, main

__all__ = ["DnfstrapApp", "main"]

if __name__ == "__main__":
    main()
