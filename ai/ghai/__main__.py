import sys

from .cli import main

if __name__ == "__main__":  # guard: DataLoader worker processes (Windows "spawn") re-import this module
    sys.exit(main())
