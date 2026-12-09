"""`python -m spec_ledger`, and the entry the frozen binary is built from: the CLI's `main`."""

import sys

from spec_ledger.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
