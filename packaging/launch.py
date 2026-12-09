"""The frozen binary's entry: the same `main` the `spec-ledger` script runs."""

import sys

from spec_ledger.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
