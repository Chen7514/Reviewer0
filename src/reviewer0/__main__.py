"""Allow running Reviewer0 via `python -m reviewer0`."""

from __future__ import annotations

import sys

from reviewer0.cli import main

if __name__ == "__main__":
    sys.exit(main())
